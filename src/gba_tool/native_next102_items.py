"""Retire competitive-shop duplicate rows and resolve their former IDs."""

import struct

from .dragonize import _allocate_best
from .item_addition import ICON_REFERENCES, ICON_TABLE, ITEM_STRIDE, ITEM_TABLE, SANITIZER, item_layout
from .item_icons import SHOP_ALIASES
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


FIRST = min(SHOP_ALIASES)
ENTRY, LITERAL = 0xD745C, 0xD7460
STOCK = GBA_BASE + SANITIZER + 1
ENTRY_BYTES = bytes.fromhex("00490847") + struct.pack("<I", STOCK)
PARAMETER_SITE = 0xD7508
PARAMETER_BEFORE = bytes.fromhex("c046c046c046c046")
PARAMETER_AFTER = bytes.fromhex("fff7a8ff0004000c")  # bl ENTRY; zero-extend the ID
LOOKUP = struct.pack("<14H", *SHOP_ALIASES.values())
EMPTY_ROW_ID = 72
EMPTY_ROW = bytes.fromhex(
    "3d3d3d3d3d3d3d3dff0000000000480000000000a0fe57080000010421e80f08000000000000000000000000"
)
TRAINER_PARTY_ITEMS = {
    754: (0x1010766, 0x101BB86, 0x101BBE6, 0x101BC46, 0x101BD36,
          0x10180DE, 0x1019BB6, 0x1019F56, 0x1019FB6, 0x101A1CE,
          0x101A3B6, 0x101B55E, 0x11872AE, 0x118734E, 0x118C8B6,
          0x118C976, 0x118CA56, 0x118DCDE, 0x118DF1E, 0x118E41E, 0x1191A7E),
    755: (0x101A326, 0x118769E, 0x118C7C6),
    756: (0x1191A0E,),
    758: (0x118750E, 0x119194E),
    759: (0x10111B6, 0x118728E, 0x118DEAE),
    760: (0x101BB26, 0x118C8D6),
    761: (0x118C8C6,),
}
FRONTIER_ITEMS = {
    0x5CECF0: 767, 0x5CECF2: 754, 0x5CECF8: 764, 0x5CECFC: 755,
    0x5CECFE: 766, 0x5CED1C: 759, 0x5CED40: 758,
}
ITEM_REFERENCES = {
    **{at: ident for ident, slots in TRAINER_PARTY_ITEMS.items() for at in slots},
    **FRONTIER_ITEMS,
}


def _program(mapping):
    return _assemble([
        ("ldr", 1, FIRST), ("h", 0x1A42),  # r2 = item ID - FIRST
        ("h", 0x2A00 | (len(SHOP_ALIASES) - 1)), ("b", 8, "stock"),
        ("ldr", 1, mapping), ("h", 0x0052, 0x5A88, 0x4770),
        ("label", "stock"), ("ldr", 1, STOCK), ("h", 0x4708),
    ])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[ENTRY:ENTRY + 8] != ENTRY_BYTES
            or rom.source[PARAMETER_SITE:PARAMETER_SITE + 8] != PARAMETER_BEFORE):
        raise RomError("Duplicate-item retirement requires the verified item sanitizer entry")
    if not rom._writable(LITERAL, LITERAL + 4):
        rom.authorize(LITERAL, LITERAL + 4, "Resolve the retired duplicate item IDs")
    if not rom._writable(PARAMETER_SITE, PARAMETER_SITE + 8):
        rom.authorize(PARAMETER_SITE, PARAMETER_SITE + 8, "Resolve the retired IDs for held item parameters")
    for at, ident in ITEM_REFERENCES.items():
        if rom.source[at:at + 2] != struct.pack("<H", ident):
            raise RomError(f"The verified held item at {at:#x} differs")
        if not rom._writable(at, at + 2):
            rom.authorize(at, at + 2, "Migrate a verified trainer or facility held item")


def _empty_row(rom, ident, *, strict=True):
    start = ITEM_TABLE + EMPTY_ROW_ID * ITEM_STRIDE
    row = bytearray(rom.source[start:start + ITEM_STRIDE])
    if row != EMPTY_ROW:
        if strict:
            raise RomError("The native empty item row differs")
        return None
    struct.pack_into("<H", row, 14, ident)
    return bytes(row)


def is_retired_row(rom, ident, at):
    """For catalog validation, admit only the exact inert row under the alias entry.

    This is a predicate: a ROM whose template row is not the verified empty row
    simply has no retired rows, so callers must not see an exception here.
    """
    if ident not in SHOP_ALIASES or rom.read(LITERAL, 4) == ENTRY_BYTES[4:]:
        return False
    row = _empty_row(rom, ident, strict=False)
    return row is not None and rom.read(at, ITEM_STRIDE) == row


def _check_installed(rom):
    entry = rom.pointer(LITERAL) - 1
    if entry == SANITIZER:
        return None
    if (rom.read(ENTRY, 4) != ENTRY_BYTES[:4] or entry % 4
            or rom.read(PARAMETER_SITE, 8) != PARAMETER_AFTER):
        raise RomError("The retired-item sanitizer entry differs")
    template = _program(0)
    # The assembler emits constants in operand order. Find the mapping that
    # reproduces the exact owned routine, including the original fallback.
    mapping = next((a for a, b in rom.allocations
                    if b - a == len(LOOKUP) and rom.read(a, len(LOOKUP)) == LOOKUP
                    and rom.read(entry, len(template)) == _program(GBA_BASE + a)), None)
    if mapping is None or (entry, entry + len(template)) not in rom.allocations:
        raise RomError("The retired-item sanitizer routine or mapping differs")
    items, _ = item_layout(rom)
    icons = rom.pointer(ICON_REFERENCES[0])
    for ident in SHOP_ALIASES:
        old = ICON_TABLE + ident * 8
        if (not is_retired_row(rom, ident, items + ident * ITEM_STRIDE)
                or rom.read(icons + ident * 8, 8) != rom.source[old:old + 8]):
            raise RomError(f"Duplicate item {ident} did not retire completely")
    for at, ident in ITEM_REFERENCES.items():
        if rom.read(at, 2) != struct.pack("<H", SHOP_ALIASES[ident]):
            raise RomError(f"Held item at {at:#x} did not migrate")
    return entry, mapping


def validate(project):
    try:
        _check_installed(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{"severity": "error", "message": f"Duplicate item retirement: {error}"}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(ENTRY, 8) != ENTRY_BYTES or rom.read(PARAMETER_SITE, 8) != PARAMETER_BEFORE:
        raise RomError("The verified item sanitizer is already changed")
    items, _ = item_layout(rom)
    icons = rom.pointer(ICON_REFERENCES[0])
    for ident, canonical in SHOP_ALIASES.items():
        high = rom.read(items + ident * ITEM_STRIDE, ITEM_STRIDE)
        low = rom.read(items + canonical * ITEM_STRIDE, ITEM_STRIDE)
        if high[:14] != low[:14] or high[18:20] != low[18:20] or high[26] != low[26]:
            raise RomError(f"The duplicate item pair {ident}/{canonical} differs")
    with rom.transaction("Retire higher-ID duplicate items and resolve their old IDs"):
        entry = _allocate_best(rom, len(_program(0)), 0, len(rom.data))
        mapping = _allocate_best(rom, len(LOOKUP), 0, len(rom.data))
        rom.write(entry, _program(GBA_BASE + mapping))
        rom.write(mapping, LOOKUP)
        for ident in SHOP_ALIASES:
            old = ICON_TABLE + ident * 8
            rom.write(items + ident * ITEM_STRIDE, _empty_row(rom, ident))
            rom.write(icons + ident * 8, rom.source[old:old + 8])
        for at, ident in ITEM_REFERENCES.items():
            if rom.read(at, 2) != struct.pack("<H", ident):
                raise RomError(f"Expected trainer or facility held item {ident} at {at:#x}")
            rom.write(at, struct.pack("<H", SHOP_ALIASES[ident]))
        rom.write(LITERAL, struct.pack("<I", GBA_BASE + entry + 1))
        rom.write(PARAMETER_SITE, PARAMETER_AFTER)
        if _check_installed(rom) != (entry, mapping):
            raise RomError("Duplicate item retirement did not read back")
    return {"aliases": SHOP_ALIASES, "sanitizer": entry, "mapping": mapping,
            "trainer_party_items": sum(map(len, TRAINER_PARTY_ITEMS.values())),
            "frontier_items": len(FRONTIER_ITEMS)}
