"""Read-only, fingerprint-locked evidence for future UE55 ID expansion research."""

import argparse
import json
from pathlib import Path
import struct
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool.project import atomic_write
from gba_tool.rom import GBA_BASE, RomImage
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path
from gba_tool.word_scan import word_sites
TABLES = {
    "species_stats": 0xF186E0, "species_names": 0xF2B790,
    "abilities": 0x17A0000, "evolutions": 0xF387C0,
    "level_up": 0x1D89518, "tm_compatibility": 0xFCD8F4,
    "tutor_compatibility": 0x1750000, "front_sprites": 0xF20A20,
    "back_sprites": 0xF22FA0, "normal_palettes": 0xF25520,
    "shiny_palettes": 0xF27AA0, "icons": 0xF2A020,
    "icon_palette_ids": 0xF2B2E0, "national_dex_map": 0xF50370,
    "move_stats": 0x1D863B9, "move_names": 0x1D3022C,
    "move_descriptions": 0x1D2AD00,
}
# These assertions verify local bytes, not that every execution path was reached.
EVIDENCE = [
    (0xDE852, "0348814200d90021", "LDR r0,[1200]; CMP r1,r0; BLS; MOV r1,0"),
    (0xDE860, "b0040000", "1200 boundary literal"),
    (0x6D40C, "00490847e97e2509", "Thumb trampoline to 0x09257EE9"),
    (0x1257EF2, "094c", "Reverse national-dex search loads 1200 into r4"),
    (0x1257EFC, "a34207d0", "CMP r3,r4; BEQ to failed search"),
    (0x1257F18, "b0040000", "Reverse national-dex search limit"),
    (0x1D00168, "294ca14217d0", "Evolution-table search compares index to 1199"),
    (0x1D00210, "af040000", "Evolution search limit"),
    (0x1D452C0, "1f4a1b041b0c934201d8", "Evolution traversal exits when index >1199"),
    (0x1D45340, "af040000", "Evolution traversal limit"),
    (0x1F0062C, "2b4f", "Another evolution traversal loads 1199 into r7"),
    (0x1F0064E, "bc42eed9", "CMP r4,r7; BLS loops"),
    (0x1F006DC, "af040000", "Another evolution traversal limit"),
    (0x1D53D48, "1848f1f70ffb0130", "Loads 937, calls 0x09D4536C, then adds 1"),
    (0x1D53DAC, "a9030000", "Random-move selection argument"),
    (0x1D59A4E, "502800d16848", "937 loaded only when earlier move ID equals 80"),
    (0x1D59BF4, "a9030000", "Context-specific 937; not proven a count"),
]


def audit(path):
    rom = RomImage.from_file(path)
    if rom.sha256 != VERIFIED_SHA256:
        raise ValueError("This audit requires the exact original UE55 ROM fingerprint")
    data = rom.source
    for offset, expected, _ in EVIDENCE:
        raw = bytes.fromhex(expected)
        assert data[offset:offset + len(raw)] == raw, f"Evidence changed at 0x{offset:X}"
    literal_users = {}
    for offset, (halfword,) in enumerate(struct.iter_unpack("<H", data)):
        if halfword & 0xF800 == 0x4800:
            pc = offset * 2
            literal = ((pc + 4) & ~3) + (halfword & 255) * 4
            if literal + 4 <= len(data):
                literal_users.setdefault(literal, []).append(f"0x{pc:X}")
    return {
        "source_sha256": rom.sha256,
        "read_only": True,
        "safe_global_id_expansion_confirmed": False,
        "native_evidence": [
            {"offset": f"0x{offset:X}", "bytes": raw, "meaning": meaning}
            for offset, raw, meaning in EVIDENCE
        ],
        "raw_constant_candidates": {
            str(value): [
                {"offset": f"0x{at:X}", "possible_thumb_ldr_users": literal_users.get(at, [])}
                for at in word_sites(data, value)
            ] for value in (1200, 1199, 938, 937)
        },
        "table_pointer_candidates": {
            name: {"table_offset": f"0x{offset:X}",
                   "raw_pointer_count": len(found := list(word_sites(data, GBA_BASE + offset))),
                   "raw_pointer_offsets": [f"0x{at:X}" for at in found]}
            for name, offset in TABLES.items()
        },
        "limitations": [
            "Raw byte matches and possible Thumb LDR users include data false positives.",
            "Synthesized constants, interior pointers and executable reachability are not covered.",
            "No ROM bytes, authorization ranges or adapter counts were changed.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", nargs="?", type=Path)
    parser.add_argument("--json", type=Path, help="Write the report to a new file")
    args = parser.parse_args(argv)
    source = args.rom or verified_rom_path()
    if source is None:
        raise SystemExit("Pass the original local UE55 ROM path")
    text = json.dumps(audit(source), ensure_ascii=False, indent=2)
    if args.json:
        atomic_write(args.json, (text + "\n").encode("utf-8"))
    print(text)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
