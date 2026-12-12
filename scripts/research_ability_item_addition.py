"""Fingerprint-locked, read-only evidence for UE55 item/ability extensions."""

import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.item_addition import (EVIDENCE, ICON_REFERENCES, ICON_TABLE,
                                    ITEM_TABLE, ITEM_STRIDE, NEW_ITEM_OFFSET,
                                    VERIFIED_SHA256)
from gba_tool.ability_addition import EVIDENCE as ABILITY_EVIDENCE


def locations(data, value):
    needle = struct.pack("<I", value)
    result, start = [], 0
    while (start := data.find(needle, start)) >= 0:
        result.append(f"0x{start:X}")
        start += 1
    return result


def audit(path):
    data = Path(path).read_bytes()
    if len(data) != 0x2000000 or hashlib.sha256(data).hexdigest() != VERIFIED_SHA256:
        raise ValueError("Requires the exact original Ultimate Emerald 5.5 ROM")
    native = list(EVIDENCE) + list(ABILITY_EVIDENCE) + [
        (0x4A820, "23f05cf9"),
        (0x6DADC, "f0b5474680b482b0804609040d0c"),
        (0x6B694, "004b1847253ad709"),
        (0x1D73A24, "03225043034b41184900c85a024b18807047"),
        (0x1D73A40, "03225043024b41184900585a7047"),
        (0x1D4A0F8, "0d235843014bc0187047"),
        (0x1C3054, "0849a40064182168"),
        (0x1D4B42C, "28f008fb04241a28eed1"),
        (0x1D55286, "1ef0dbfb3528e0d1"),
    ]
    for at, expected in native:
        raw = bytes.fromhex(expected)
        assert data[at:at + len(raw)] == raw, f"Native evidence differs at 0x{at:X}"
    for at in ICON_REFERENCES:
        assert struct.unpack_from("<I", data, at)[0] == 0x08000000 + ICON_TABLE
    blank = data[NEW_ITEM_OFFSET:NEW_ITEM_OFFSET + ITEM_STRIDE]
    assert struct.unpack_from("<H", blank, 14)[0] == 0
    assert all(data[ITEM_TABLE + i * ITEM_STRIDE:ITEM_TABLE + (i + 1) * ITEM_STRIDE] == blank for i in range(800, 858))
    assert ITEM_TABLE + 858 * ITEM_STRIDE == ICON_TABLE
    assert ICON_TABLE + 800 * 8 == 0xFCD8F4
    return {
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "read_only": True,
        "native_evidence": [{"offset": f"0x{at:X}", "bytes": expected} for at, expected in native],
        "items": {
            "table": "0xFC2C7C", "record_size": 44,
            "declared_catalog_count": 800, "physical_initialized_blank_ids": [800, 857],
            "native_sanitizer": "0xFD7BC4", "native_maximum_inclusive": 800,
            "native_reserved_id": 377, "implemented_new_id": 800,
            "verified_effect_template": 181,
            "icon_table": "0xFCBFF4", "icon_count": 800,
            "icon_relocation_references": [f"0x{at:X}" for at in ICON_REFERENCES],
            "icon_pointer_raw_matches": locations(data, 0x08000000 + ICON_TABLE),
            "minimum_icon_allocation_bytes": 801 * 8,
            "adjacent_table": "0xFCD8F4 TM compatibility; never append icons in place",
        },
        "abilities": {
            "name_table": "0x1D03068", "name_stride": 13, "count": 342,
            "description_pointers": "0x1D00218",
            "name_pointer_raw_matches": locations(data, 0x09D03068),
            "description_pointer_raw_matches": locations(data, 0x09D00218),
            "species_ability_getters": ["0x1D73A24", "0x1D73A40"],
            "value_width": "u16 in verified species lookup; no ability-ID bounds in these getters",
            "direct_native_id_comparisons": [
                {"offset": "0x1D4B432", "id": 26},
                {"offset": "0x1D5528A", "id": 53},
            ],
            "new_effect_extension_verified": True,
            "implemented_new_id": 342,
            "implemented_effect": "earth_eater",
            "absorb_dispatch_hook": "0x1D4672C",
            "local_u16_record_hook": "0x1D48494",
            "native_heal_and_immunity_body": "0x1D46848",
            "reason": "A dedicated Thumb hook handles ID 342 plus Ground move type; names and descriptions alone never define behavior.",
        },
        "limitations": [
            "Only item ID 800 and template 181 are implemented; physical blank rows above it are rejected by the native sanitizer.",
            "An arbitrary use-item template can require another item-effect array, callbacks and special-ID handling.",
            "Raw pointer matches alone do not prove completeness or executable reachability.",
            "Unicorn native CPU execution covers absorb behavior; full game emulator and hardware regression remain unverified.",
        ],
    }


if __name__ == "__main__":
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else verified_rom_path()
    if source is None:
        raise SystemExit("Pass the local original UE55 ROM path")
    print(json.dumps(audit(source), ensure_ascii=False, indent=2))
