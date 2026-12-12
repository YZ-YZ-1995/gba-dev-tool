#!/usr/bin/env python3
"""Read-only audit of how far the four UE55 ID caps can be extended.

The original add-* commands reserve one ID per category (1200/938/342/800).
This script measures, from the verified ROM bytes and the reviewed source
constants, what a capacity of N new IDs per category would require:

  * how many rows each native table must gain,
  * which hardcoded native count literals must change,
  * which byte fields actually store the IDs (and their widths),
  * how much allocation space the verified recovery pools provide,
  * which parts of the current engine are structurally single-slot.

Run directly from the checkout. Optional reports use a new output path.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gba_tool import capacity, catalogs, item_addition, move_addition, species_addition
from gba_tool.project import atomic_write
from gba_tool.rom import RomImage
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path
from gba_tool.word_scan import word_sites


def scan_u16(source, value):
    needle = struct.pack("<H", value)
    found, at = [], 0
    while True:
        at = source.find(needle, at)
        if at < 0:
            break
        found.append(at)
        at += 1
    return found


def native_counts(source):
    """Reviewed count endpoints the current engine patches, plus neighbors."""
    out = {}
    for at, (old, new) in species_addition.COUNT_PATCHES.items():
        out[hex(at)] = {"category": "species", "before": old, "after": new,
                        "bytes": source[at:at + 4].hex()}
    out[hex(move_addition.RANDOM_MAXIMUM)] = {
        "category": "move", "before": struct.unpack_from("<I", source, move_addition.RANDOM_MAXIMUM)[0],
        "after": None, "bytes": source[move_addition.RANDOM_MAXIMUM:move_addition.RANDOM_MAXIMUM + 4].hex()}
    return out


def table_tail(source, base, stride, count, extra=4):
    """Bytes immediately after the last reviewed row; FF/00 does not imply free."""
    at = base + count * stride
    return {"offset": hex(at), "next_rows_hex": source[at:at + stride * extra].hex(),
            "all_ff": source[at:at + stride * extra] == b"\xff" * stride * extra,
            "all_zero": source[at:at + stride * extra] == b"\x00" * stride * extra}


def capacity_report(rom, path=None):
    source = rom.source
    species_strides = {name: stride for name, (_, stride) in species_addition.TABLES.items()}
    species_total = sum(species_strides.values())
    move_total = 12 + 13 + 4 + 4  # stats, names, description ptr, animation
    ability_total = 13 + 4
    item_total = item_addition.ITEM_STRIDE + 8  # record + icon table cell

    recovery = {
        "bootstrap_bytes": 0x111C800 - 0x1110C00,
        "retired_species_table_bytes": sum(base_stride[1] * species_addition.SOURCE_COUNT
                                           for base_stride in species_addition.TABLES.values()),
        "note": "SourceSpaceRecovery retires the original 19 species tables and an owned icon bank; "
                "frame constant folding is a reviewed prerequisite.",
    }
    recovery["total_approx"] = recovery["bootstrap_bytes"] + recovery["retired_species_table_bytes"]

    tails = {
        "species": table_tail(source, *species_addition.TABLES["species"], species_addition.SOURCE_COUNT),
        "moves": table_tail(source, move_addition.STATS, 12, 938),
        "abilities": table_tail(source, catalogs.ABILITY_NAMES_OFFSET, 13, catalogs.ABILITY_COUNT),
        "items": table_tail(source, catalogs.ITEM_OFFSET, catalogs.ITEM_STRIDE, catalogs.ITEM_COUNT),
    }

    # ID-carrying fields, derived from the reviewed struct layouts.
    id_widths = {
        "species": {
            "species_id_in_save": "u16 (gen3 Pokemon struct); native count loops compared below",
            "abilities": "3 x u16 in species_abilities (stride 6)",
            "items": "2 x u16 in species record +12/+14",
            "evolutions.target": "u16",
            "level_up moves": "u16 (20001..21200 is a level|move encoding)",
        },
        "moves": {
            "move_id": "u16 in learnsets / TM / tutor references",
            "effect": "u8 battle effect selector, NOT the move ID (max 255 effects)",
        },
        "abilities": {
            "ability_id": "u16 via the reviewed Earth Eater hook; native species row stores 3 x u16",
        },
        "items": {
            "item_id": "u16 in species carried-item slots and wild item tables",
            "hold_effect": "u8 (ITEM_FIELDS hold_effect uses 'B')",
        },
    }

    caps = {}
    for name, base, per_row, source_count in (
        ("species", 1200, species_total, species_addition.SOURCE_COUNT),
        ("moves", 938, move_total, 938),
        ("abilities", 342, ability_total, catalogs.ABILITY_COUNT),
        ("items", 800, item_total, catalogs.ITEM_COUNT),
    ):
        caps[name] = {
            "source_count": source_count,
            "current_new_ids": 1,
            "rows_per_new_id": per_row,
            "bytes_per_new_id": per_row,
            "first_new_id": base,
            "formula": f"relocated table size = ({source_count} + N) * stride per table",
            "structural_single_slot": [],
        }

    caps["species"]["structural_single_slot"] = [
        "FIXED_NEW_BYTES / CRY_NEW_OFFSET are computed for ID 1200 only",
        "COUNT_PATCHES values are fixed 1199/1200/1201 literals",
        "add_species() allocates (SOURCE_COUNT + 1) rows exactly once",
        "validate() compares ANCILLARY tables to a 1201-row expected buffer",
        "Space recovery retires exactly the 19 source tables",
        "cries.py SPECIES_COUNT / TONE_COUNT / RESERVED_SPECIES are fixed",
    ]
    caps["moves"]["structural_single_slot"] = [
        "NEW_ANIMATION = ANIMATIONS + 938 * 4 (one animation slot)",
        "RANDOM_MAXIMUM literal 937 is patched during add_move",
        "SLICING_MOVES list has 19 + terminator entries",
        "template_id property reads only ID 938's row",
    ]
    caps["abilities"]["structural_single_slot"] = [
        "ABILITY_ID = 342 is embedded in the generated Thumb stub literal pool",
        "EVIDENCE / HOOK / RECORD_HOOK install one dispatcher",
        "catalogs._sync_abilities only accepts 342 or 343",
    ]
    caps["items"]["structural_single_slot"] = [
        "NEW_ITEM_OFFSET = ITEM_TABLE + 800 * 44 is the single verified spare slot",
        "icon table is reallocated as (800 + 1) * 8 bytes",
        "catalogs.activate_item_slot only accepts index 800",
        "_sync_item_slot only understands 800 / 801",
    ]

    envelope = capacity.native_envelope(rom)
    report = {
        "source_sha256": VERIFIED_SHA256,
        "verified_rom": str(path if path is not None else verified_rom_path()),
        "measured_native_envelope": envelope,
        "expansion_verdict": {
            "mechanism": "capacity.py: one atomic, undoable growth transaction per plan",
            "max_new_ids": capacity.MAX_NEW_IDS,
            "native_limits": capacity.NATIVE_MAX,
            "reviewed_limits": capacity.REVIEWED_MAX,
            "species_requires_extra_table_relocation": True,
            "extra_ability_ids_are_inert": True,
            "byte_exact_single_id_baseline_sha256":
                "55d688bb8d737c29dd7baa1b5657b2686be31d53f38ff8ff4c67c7483e02e2ef",
            "emulator_verified": False,
            "limits_are_rejected_not_silently_written": True,
        },
        "native_count_endpoints": native_counts(source),
        "table_tails": tails,
        "id_widths": id_widths,
        "recovery_space": recovery,
        "categories": caps,
        "literal_inventory": {
            "species_1199_u32": [hex(at) for at in word_sites(source, 1199)],
            "species_1200_u32": [hex(at) for at in word_sites(source, 1200)][:24],
            "move_937_u32": [hex(at) for at in word_sites(source, 937)],
            "ability_342_u16": [hex(at) for at in scan_u16(source, 342)][:24],
            "item_800_u16": [hex(at) for at in scan_u16(source, 800)][:24],
        },
    }
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=None)
    ap.add_argument("--json", type=Path, help="Write the report to a new file")
    args = ap.parse_args(argv)
    path = args.rom or verified_rom_path()
    if path is None:
        raise SystemExit("No verified ROM found")
    rom = RomImage.from_file(path)
    if rom.sha256 != VERIFIED_SHA256:
        raise SystemExit("Capacity audit requires the exact verified UE55 source")
    report = capacity_report(rom, path.resolve())
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        atomic_write(args.json, (text + "\n").encode("utf-8"))
    print(text)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
