"""Read-only inventory of the verified UE55 native content tables.

Produces artifacts/content-catalog.json by default. Nothing here grants free-space
write permission, and no ROM byte is modified. Every number comes from the local ROM
with the exact expected SHA-256, never from another game version.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool import native_catalog
from gba_tool.native_catalog import (
    EVOLUTIONS, EVO_STRIDE, ITEMS, ITEM_COUNT, ITEM_STRIDE, SPECIES, SPECIES_COUNT, SPECIES_STRIDE,
)
from gba_tool.project import atomic_write
from gba_tool.rom import RomImage
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path


def audit(path):
    rom = RomImage.from_file(path)
    if rom.sha256 != VERIFIED_SHA256:
        raise SystemExit("The verified UE55 source ROM is required")
    raw = rom.source
    move_ids = range(1, native_catalog.MOVE_COUNT)
    animation_counts = Counter(native_catalog.move_animation(raw, i) for i in move_ids)
    templates = native_catalog.effect_templates(raw)

    effects = defaultdict(lambda: {"count": 0, "samples": [], "chances": set(),
                                   "targets": set(), "unique_identifiable_templates": 0})
    for i in move_ids:
        row = native_catalog.move_row(raw, i)
        key = row[0]
        info = effects[key]
        info["count"] += 1
        if len(info["samples"]) < 6:
            info["samples"].append(i)
        info["chances"].add(row[5])
        info["targets"].add(row[6])
        if i in templates:
            info["unique_identifiable_templates"] += 1

    evolutions = defaultdict(lambda: {"count": 0, "samples": [], "parameter_range": [65535, 0],
                                      "target_range": [65535, 0]})
    for species in range(SPECIES_COUNT):
        for slot in range(5):
            at = EVOLUTIONS + species * EVO_STRIDE + slot * 8
            method, qualifier, parameter, target, auxiliary = struct.unpack_from("<BBHHH", raw, at)
            if not (method or qualifier or parameter or target or auxiliary):
                continue
            info = evolutions[method]
            info["count"] += 1
            if len(info["samples"]) < 6:
                info["samples"].append({"species": species, "parameter": parameter, "target": target})
            info["parameter_range"][0] = min(info["parameter_range"][0], parameter)
            info["parameter_range"][1] = max(info["parameter_range"][1], parameter)
            info["target_range"][0] = min(info["target_range"][0], target)
            info["target_range"][1] = max(info["target_range"][1], target)

    hold_effects = defaultdict(lambda: {"count": 0, "samples": [], "pockets": set(),
                                        "item_types": set(), "callbacks": set()})
    for item in range(ITEM_COUNT):
        at = ITEMS + item * ITEM_STRIDE
        effect = raw[at + 18]
        info = hold_effects[effect]
        info["count"] += 1
        if len(info["samples"]) < 6:
            info["samples"].append(item)
        info["pockets"].add(raw[at + 26])
        info["item_types"].add(raw[at + 27])
        info["callbacks"].add(raw[at + 28:at + 44].hex())

    wild_items = Counter()
    for species in range(SPECIES_COUNT):
        wild_items.update(struct.unpack_from("<HH", raw, SPECIES + species * SPECIES_STRIDE + 12))

    return {
        "source_sha256": VERIFIED_SHA256,
        "move_effect_count": len(effects),
        "move_effects": {str(k): {**v, "chances": sorted(v["chances"]), "targets": sorted(v["targets"])}
                         for k, v in sorted(effects.items())},
        "unique_identifiable_templates": len(templates),
        "template_ids": sorted(templates),
        "templates": {str(k): templates[k] for k in sorted(templates)},
        "animation_pointer_reuse": sum(1 for count in animation_counts.values() if count > 1),
        "evolution_methods": {str(k): v for k, v in sorted(evolutions.items())},
        "item_hold_effects": {str(k): {**{name: value for name, value in v.items() if name != "callbacks"},
                                        "pockets": sorted(v["pockets"]),
                                        "item_types": sorted(v["item_types"]),
                                        "callback_variants": len(v["callbacks"])}
                              for k, v in sorted(hold_effects.items())},
        "wild_held_item_top": wild_items.most_common(12),
        "wild_held_item_nonzero_species": sum(1 for s in range(SPECIES_COUNT)
                                              if any(struct.unpack_from("<HH", raw, SPECIES + s * SPECIES_STRIDE + 12))),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="Path to the verified UE55 baseline")
    parser.add_argument("--json", type=Path, help="Write the report to a new file")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    source = args.rom or verified_rom_path()
    if source is None:
        raise SystemExit("Verified local ROM not found")
    report = audit(source)
    output = args.json or ROOT / "artifacts" / "content-catalog.json"
    atomic_write(output, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                 replace=args.json is None)
    print(json.dumps({"source_sha256": report["source_sha256"],
                      "move_effect_count": report["move_effect_count"],
                      "unique_identifiable_templates": report["unique_identifiable_templates"],
                      "template_ids_first_20": report["template_ids"][:20],
                      "animation_pointer_reuse": report["animation_pointer_reuse"],
                      "evolution_methods": sorted(int(k) for k in report["evolution_methods"]),
                      "item_hold_effect_ids": sorted(int(k) for k in report["item_hold_effects"]),
                      "item_hold_effect_181": report["item_hold_effects"].get("181"),
                      "wild_held_item_nonzero_species": report["wild_held_item_nonzero_species"],
                      "output": str(output)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
