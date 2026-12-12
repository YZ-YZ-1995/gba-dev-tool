"""Three-hit Triple Dive using the native Surging Strikes battle script."""

from . import gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 952, 895
TEMPLATE_ROW = bytes.fromhex("62190b640500000033000009")
NUMERIC_ROW = bytes.fromhex("00230b5f0a00000033000009")
EXPECTED_ROW = bytes.fromhex("62230b5f0a00000033000009")
# shortcut: the original Surging Strikes animation is borrowed until dedicated art exists.
DESCRIPTION = "连续三次以水花冲击对手。"


def install(project):
    """Upgrade the unchanged numeric-only slot, preserving all existing moves."""
    rom, manager, traits = project.rom, project.move_addition, project.native_move_traits
    row = next(x for x in gen9.load_pack()["moves"] if x["key"] == "triple_dive")
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout["count"] <= MOVE
            or row["fields"] != {"power": 35, "accuracy": 95, "pp": 10, "priority": 0}
            or row["type_name"] != "WATER" or row["category_name"] != "PHYSICAL"
            or row["target"] != "TARGET_SELECTED"
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW):
        raise RomError("Triple Dive pinned source or move table differs")
    if (rom.read(0x1D046D0, 4) != bytes.fromhex("0e53d009")
            or rom.read(0x1D0530E, 0x17A) != rom.source[0x1D0530E:0x1D05488]):
        raise RomError("Triple Dive native three-hit script differs")
    at = manager.offset("stats") + MOVE * 12
    animation = ANIMATIONS + MOVE * 4
    baseline_description = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], "little") - 0x08000000
    record = project.adapter.get_record("moves", MOVE)
    if (record["name"] != "三连钻" or rom.read(at, 12) != NUMERIC_ROW
            or rom.read(animation, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset("descriptions") + (MOVE - 1) * 4) != baseline_description
            or any(MOVE in entry["members"] for entry in traits.layout.values())):
        raise RomError("Triple Dive numeric slot is occupied or its native traits differ")
    encode_text(DESCRIPTION)
    with rom.transaction("Upgrade Triple Dive to native three-hit script"):
        rom.write(at, EXPECTED_ROW)
        rom.write(animation, rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        project.adapter.update_record("moves", MOVE, {"description": DESCRIPTION})
        if (rom.read(at, 12) != EXPECTED_ROW or project.adapter.get_record("moves", MOVE)["description"] != DESCRIPTION
                or manager.template_for(MOVE) != TEMPLATE):
            raise RomError("Triple Dive failed byte-level verification")
    return {"move": MOVE, "template": TEMPLATE, "hits": 3, "accuracy_checks": 1,
            "description_bytes": len(encode_text(DESCRIPTION)), "full_battle_verified": False}
