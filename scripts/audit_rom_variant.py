#!/usr/bin/env python3
"""Read-only audit of a candidate ROM against the verified UE55 evidence inventory.

The editor authorizes writes by exact source fingerprint plus a set of reviewed
native byte/pointer facts. A different ROM build may share the layout but not
the engine code, so this script answers one question before any adapter is
registered: does the candidate still satisfy every piece of evidence the write
paths depend on?

Usage:
    python scripts/audit_rom_variant.py <rom.gba> [--baseline base.gba] [--json out.json]

No ROM or project file is written.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gba_tool import (ability_addition, adapters, cries, egg_expansion,  # noqa: E402
                      frame_compaction, item_addition, move_addition,
                      native_catalog, reference_data, resource_manager,
                      space_recovery, species_addition)
from gba_tool.rom import GBA_BASE, RomImage  # noqa: E402
from gba_tool.project import atomic_write
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path


def byte_evidence(source):
    """All hardcoded machine-code / literal checks the write paths perform."""
    checks = []

    def add(group, at, expected: bytes, note=""):
        actual = source[at:at + len(expected)]
        checks.append({"group": group, "offset": hex(at), "match": actual == expected,
                       "expected": expected.hex(), "actual": actual.hex(), "note": note})

    for mod, name in ((item_addition, "item"), (move_addition, "move"),
                      (ability_addition, "ability")):
        for at, raw in mod.EVIDENCE:
            if isinstance(raw, bytes):
                data = raw
            else:
                data = bytes.fromhex(raw)
            add(name, at, data)

    for at, expected in egg_expansion.NATIVE_EVIDENCE:
        add("egg", at, bytes.fromhex(expected))

    for at, expected in frame_compaction.EVIDENCE.items():
        add("frame", at, bytes.fromhex(expected))
    for at, (before, _) in frame_compaction.PATCHES.items():
        add("frame_patch", at, before)

    add("ability_hook", ability_addition.HOOK, ability_addition.HOOK_BEFORE)
    add("ability_hook", ability_addition.RECORD_HOOK, ability_addition.RECORD_HOOK_BEFORE)
    return checks


def pointer_evidence(source):
    """Hardcoded pointers/counters that the relocation paths assume."""
    checks = []

    def add(group, at, expected, size=4):
        raw = struct.pack("<I", expected) if size == 4 else struct.pack("<H", expected)
        actual = source[at:at + size]
        checks.append({"group": group, "offset": hex(at), "match": actual == raw,
                       "expected": raw.hex(), "actual": actual.hex()})

    for at in item_addition.ICON_REFERENCES:
        add("item_icon", at, GBA_BASE + item_addition.ICON_TABLE)
    for at in ability_addition.NAME_REFERENCES:
        add("ability_name", at, GBA_BASE + ability_addition.NAME_TABLE)
    for at in ability_addition.DESCRIPTION_REFERENCES:
        add("ability_desc", at, GBA_BASE + ability_addition.DESCRIPTION_TABLE)
    for at in egg_expansion.POINTERS:
        add("egg_pointer", at, GBA_BASE + egg_expansion.SOURCE_OFFSET)
    for at in move_addition.DESCRIPTION_REFERENCES:
        add("move_desc", at, GBA_BASE + move_addition.DESCRIPTIONS)
    for at in move_addition.PP_REFERENCES:
        add("move_pp", at, GBA_BASE + move_addition.STATS + 4)
    for at, (old, _) in species_addition.COUNT_PATCHES.items():
        add("species_count", at, old)
    for key, refs in species_addition.EXTRA_REFERENCES.items():
        base = species_addition.TABLES[key][0]
        for at, expected in refs:
            if expected is not None:
                add("species_internal", at, GBA_BASE + base + expected)
    for at in frame_compaction.REFERENCES:
        add("frame_ref", at, frame_compaction.SOURCE_TABLE + GBA_BASE)
    return checks


def structural_evidence(source):
    """Table-derived invariants that must hold regardless of table contents."""
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "match": bool(ok), "detail": detail})

    slicing = struct.pack("<20H", *move_addition.SLICING_MOVES, 65535)
    got = source[move_addition.SLICING_TABLE:move_addition.SLICING_TABLE + 40]
    add("move_slicing_list", got == slicing, got.hex())

    try:
        refs = species_addition.reference_map(source)
        add("species_reference_map", True, {k: len(v) for k, v in refs.items()})
    except Exception as exc:  # noqa: BLE001 - report, never abort the audit
        add("species_reference_map", False, str(exc))

    stats = move_addition._matches(source, GBA_BASE + move_addition.STATS)
    names = move_addition._matches(source, GBA_BASE + move_addition.NAMES)
    add("move_stats_refs_271", len(stats) == 271, f"count={len(stats)}")
    add("move_names_refs_57", len(names) == 57, f"count={len(names)}")

    try:
        templates = native_catalog.effect_templates(source)
        add("move_effect_templates", len(templates) > 0, f"count={len(templates)}")
    except Exception as exc:  # noqa: BLE001
        add("move_effect_templates", False, str(exc))
    return checks


def construction_evidence(rom):
    """Try building the adapter and every write manager with the candidate fingerprint."""
    fingerprint = rom.sha256
    results = []
    modules = (ability_addition, cries, item_addition, move_addition,
              resource_manager, space_recovery)
    source_modules = (egg_expansion, frame_compaction, species_addition)
    with ExitStack() as stack:
        stack.enter_context(patch.object(adapters, "ULTIMATE_SHA256", fingerprint))
        stack.enter_context(patch.dict(adapters.ADAPTERS, {fingerprint: adapters.UltimateEmerald55Adapter}))
        stack.enter_context(patch.object(reference_data, "ULTIMATE_SHA256", fingerprint))
        for mod in modules:
            stack.enter_context(patch.object(mod, "VERIFIED_SHA256", fingerprint))
        for mod in source_modules:
            stack.enter_context(patch.object(mod, "SOURCE_SHA256", fingerprint))

        try:
            adapter = adapters.detect_adapter(rom)
        except Exception as exc:  # noqa: BLE001
            results.append({"component": "adapter", "ok": False, "error": str(exc)})
            return results
        results.append({"component": "adapter", "ok": True})
        try:
            issues = adapter.validate()
            errors = [i for i in issues if i["severity"] == "error"]
            results.append({"component": "adapter.validate", "ok": not errors,
                            "error_count": len(errors), "sample": errors[:5]})
        except Exception as exc:  # noqa: BLE001
            results.append({"component": "adapter.validate", "ok": False, "error": str(exc)})

        constructors = (
            ("item_addition", lambda: item_addition.ItemAddition(rom, adapter)),
            ("move_addition", lambda: move_addition.MoveAddition(rom, adapter)),
            ("ability_addition", lambda: ability_addition.AbilityAddition(rom, adapter)),
            ("species_addition", lambda: species_addition.SpeciesAddition(rom, adapter)),
            ("resource_manager", lambda: resource_manager.ResourceManager(rom, adapter)),
            ("cries", lambda: cries.CryManager(rom, adapter)),
            ("egg_expansion", lambda: egg_expansion.EggExpansion(rom)),
            ("frame_compaction", lambda: frame_compaction.FrameCompaction(rom, adapter)),
        )
        for name, factory in constructors:
            try:
                factory()
                results.append({"component": name, "ok": True})
            except Exception as exc:  # noqa: BLE001
                results.append({"component": name, "ok": False, "error": str(exc)})
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit a candidate ROM variant (read-only)")
    ap.add_argument("rom", type=Path)
    ap.add_argument("--baseline", type=Path, help="Path to the verified UE55 baseline")
    ap.add_argument("--json", type=Path, help="Write the report to a new file")
    args = ap.parse_args(argv)

    rom = RomImage.from_file(args.rom)
    source = rom.source
    baseline = args.baseline or verified_rom_path()
    if baseline is None:
        ap.error("Pass --baseline with the verified UE55 source ROM")
    base = RomImage.from_file(baseline)
    if base.sha256 != VERIFIED_SHA256:
        ap.error("--baseline must match the verified UE55 source SHA-256")

    byte_checks = byte_evidence(source)
    pointer_checks = pointer_evidence(source)
    structural = structural_evidence(source)
    construction = construction_evidence(RomImage(source))

    groups = {}
    for item in byte_checks + pointer_checks:
        g = item["group"]
        groups.setdefault(g, [0, 0])
        groups[g][0] += 1
        groups[g][1] += 0 if item["match"] else 1

    report = {
        "candidate": str(args.rom.resolve()),
        "size": len(source),
        "sha256": rom.sha256,
        "verified_sha256": VERIFIED_SHA256,
        "same_fingerprint": rom.sha256 == VERIFIED_SHA256,
        "differing_bytes": sum(a != b for a, b in zip(source, base.source)) + abs(len(source) - len(base.source)),
        "evidence_groups": {g: {"checked": c, "mismatched": m} for g, (c, m) in groups.items()},
        "mismatched_evidence": [i for i in byte_checks + pointer_checks if not i["match"]],
        "structural": structural,
        "construction": construction,
        "verdict": None,
    }
    failed_bytes = [i for i in byte_checks + pointer_checks if not i["match"]]
    failed_struct = [i for i in structural if not i["match"]]
    failed_ctor = [i for i in construction if not i["ok"]]
    report["verdict"] = {
        "byte_evidence_ok": not failed_bytes,
        "structural_ok": not failed_struct,
        "construction_ok": not failed_ctor,
        "safe_to_register_as_verified": not (failed_bytes or failed_struct or failed_ctor),
        "failed_count": {"bytes": len(failed_bytes), "structural": len(failed_struct),
                          "construction": len(failed_ctor)},
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        atomic_write(args.json, (text + "\n").encode("utf-8"))
    print(text)
    return 0 if report["verdict"]["safe_to_register_as_verified"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
