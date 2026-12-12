"""Read-only, repeatable native evidence and allocation plan for species 1200."""

import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool.rom_profiles import verified_rom_path

from gba_tool.rom import RomImage
from gba_tool.species_addition import (
    SpeciesAddition, SOURCE_SHA256, TABLES, EXCLUDED_BASE_MATCHES,
    FRONT_ANIM, FRONT_DELAY, NATIONAL_MAP, REGIONAL_MAP, CRY_NEW_OFFSET,
)


EVIDENCE = (
    (0x6A734, "5ea90608", "MON_DATA_SPECIES getter dispatch points to 0x806A95E"),
    (0x6A970, "4e463488", "Getter reads a complete u16 species from secure substruct 0"),
    (0x6AE60, "2cb00608", "MON_DATA_SPECIES setter dispatch points to 0x806B02C"),
    (0x6B02C, "217860780002091840460180", "Setter reconstructs two source bytes and stores a u16 species"),
    (0xDE888, "0088fff7dfff", "Battle species u16 is passed to sanitizer 0xDE84C"),
    (0xDE852, "0348814200d90021", "Sanitizer retains values <= its literal 1200"),
    (0xDE860, "b0040000", "Inclusive sanitizer limit already admits species 1200"),
    (0x1257EF0, "084b094c1a68", "Reverse national lookup indirectly reads 0x6D448 and count 1200"),
    (0x1257F18, "b0040000", "Reverse national lookup scans existing 1200 map entries"),
    (0x6D4AE, "03480139490009180888", "Species-to-national lookup uses (species-1)*2"),
    (0x6D4D2, "03480139490009180888", "Species-to-regional lookup uses (species-1)*2"),
    (0x17F474, "00b50004000c034940180078", "Back-animation lookup directly indexes by full u16 species"),
    (0x6EDA6, "0d48013c26183078", "Front animation delay uses species-1 indexing"),
    (0x6EDCE, "064820180078", "Front animation selection uses the same species-1 index"),
    (0x125797E, "bb230c19db00e118", "Dex flag storage starts at SaveBlock1+0x5D8"),
    (0x125798C, "ac23db009c466444", "Second dex flag array starts at SaveBlock1+0x560"),
    (0x12579E4, "e0187822002100f082fc", "Dex reset clears 0x78 bytes at first flag location"),
    (0x12579EE, "bb23db00e01878220021", "Dex reset also clears 0x78 bytes at second location"),
    (0x1D00168, "294ca14217d0", "Evolution scan has an exclusive upper bound"),
    (0x1D45340, "af040000", "Second evolution traversal inclusive maximum is 1199"),
    (0x1F0064E, "bc42eed9", "Third evolution traversal loops while index <= maximum"),
    (0x1F01B40, "634500d9", "Fourth evolution traversal loops while index <= maximum"),
)


def thumb_literal_users(source, literal):
    result = []
    for pc in range(max(0, literal - 1024) & ~1, literal & ~1, 2):
        half = struct.unpack_from("<H", source, pc)[0]
        if half & 0xF800 == 0x4800 and ((pc + 4) & ~3) + (half & 255) * 4 == literal:
            result.append(pc)
    return result


def audit(path):
    source = Path(path).read_bytes()
    if len(source) != 0x2000000 or hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError("Requires the exact original local UE55 source ROM")
    for at, raw, _ in EVIDENCE:
        expected = bytes.fromhex(raw)
        assert source[at:at + len(expected)] == expected, f"Native evidence differs at 0x{at:X}"
    manager = SpeciesAddition(RomImage(source))
    result = manager.prepare()
    result["read_only"] = True
    result["native_evidence"] = [{"offset": at, "before": raw, "meaning": meaning}
                                 for at, raw, meaning in EVIDENCE]
    for table in result["tables"].values():
        for ref in table["references"]:
            ref["thumb_ldr_users"] = thumb_literal_users(source, ref["offset"])
            ref["classification"] = ("gf_rom_header" if ref["offset"] < 0x200 else
                                     "name_selector_data" if 0x18795A0 <= ref["offset"] < 0x1879630 else
                                     "native_thumb_literal")
            assert ref["classification"] != "native_thumb_literal" or ref["thumb_ldr_users"]
    assert len(TABLES) == 19
    assert source[FRONT_ANIM:FRONT_ANIM + 1200] == bytes(1200)
    assert source[0xF51F90:0xF51F90 + 1200] == bytes(1200)
    assert source[0xF52440:0xF53700] == struct.pack("<I", 0x08308CBC) * 1200
    result["not_relocated"] = {
        "front_animation_ids": {"offset": FRONT_ANIM, "count": 1200, "index": "species-1"},
        "front_animation_delay": {"offset": FRONT_DELAY, "count": 1200, "index": "species-1"},
        "national_map": {"offset": NATIONAL_MAP, "count": 1200, "initialize_new_slot": 1199},
        "regional_map": {"offset": REGIONAL_MAP, "count": 1200, "initialize_new_slot": 1199},
        "hoenn_to_national_map": {"offset": 0xF50CD0, "reason": "Existing dex number is reused"},
        "cry_mapping": {"offset": CRY_NEW_OFFSET, "initialize": 0},
        "cry_tones": {"offsets": [0xF484E0, 0xF4BD20], "reason": "New mapping reuses valid cry index 0"},
    }
    result["excluded_pointer_like_bytes"] = {
        key: [{"offset": at, "before": source[at:at + 4].hex()} for at in sorted(offsets)]
        for key, offsets in EXCLUDED_BASE_MATCHES.items()
    }
    from gba_tool.resources import _decode_lz77
    sprite_443 = struct.unpack_from("<I", source, 0xF20A20 + 443 * 8)[0] - 0x08000000
    _, consumed = _decode_lz77(source[sprite_443:sprite_443 + 0x10000], 0x10000, allow_overrun=True)
    assert sprite_443 == 0x12A1368 and consumed == 1454
    assert sprite_443 <= 0x12A14DC < sprite_443 + consumed
    result["excluded_pointer_like_bytes"]["tutor"][0].update(
        owner="species 443 front sprite compressed stream", owner_start=sprite_443, owner_bytes=consumed)
    result["excluded_pointer_like_bytes"]["species_abilities"][0].update(
        owner="item 302 hold effect / parameter / description-pointer fragment", owner_record_offset=18)
    result["retained_independent_overlap"] = [
        {"offset": at, "before": source[at:at + 4].hex(), "points_to": 0x1754AF0,
         "reason": "An independent trainer structure begins at the final legacy compatibility row"}
        for at in (0xFF053C, 0xFF06B8, 0x1F0514C)
    ]
    result["save_capacity"] = {"species_field_bits": 16, "dex_flag_bytes_per_array": 120,
                               "dex_flag_capacity": 960, "new_national_dex": 1}
    result["reclaimable_regions_granted"] = []
    result["limitations"] = [
        "Raw interior matches without classified references are not rewritten.",
        "No free-space evidence or writable allocation is created by this report.",
        "Static native evidence is not emulator or hardware gameplay regression.",
        "Only species 1200 from source template 1 is implemented; broader engine expansion is not implied.",
    ]
    return result


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else verified_rom_path()
    if path is None:
        raise SystemExit("Pass the local original UE55 ROM path")
    print(json.dumps(audit(path), ensure_ascii=False, indent=2))
