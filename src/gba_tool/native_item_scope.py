"""Retire out-of-scope appended items without reassigning their saved IDs."""

import struct

from . import item_numbering, native_gimmighoul_coin_cap as bag
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import (ICON_REFERENCES, ICON_TABLE, ITEM_STRIDE, ITEM_TABLE,
                            NEW_ITEM_ID, VERIFIED_TEMPLATE, item_layout)
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble


LAST_ITEM = 1186
TERA_ITEMS = (804, *range(815, 833), 858, 863)
# The two armor barter materials and Gimmighoul coins are evolution costs.
KEPT = frozenset((*TERA_ITEMS, *range(810, 815), *range(833, 844), *range(845, 848),
                  *range(850, 857), 859, 1000, 1069, 1106, *range(1174, 1186)))
RETIRED = tuple(ident for ident in range(NEW_ITEM_ID, LAST_ITEM + 1) if ident not in KEPT)
MASK = sum(1 << (ident - NEW_ITEM_ID) for ident in RETIRED).to_bytes((LAST_ITEM - NEW_ITEM_ID + 8) // 8, 'little')
COMPACT_MASK = sum(1 << (ident - NEW_ITEM_ID) for ident in range(NEW_ITEM_ID, LAST_ITEM + 1)
                   if not item_numbering.FIRST <= ident <= item_numbering.LAST).to_bytes(len(MASK), 'little')
NAME = encode_text('已移除', 14)
DESCRIPTION = encode_text('该道具已移除。')
HELD_ADD_CALLS = (0x1B1E1E, 0x1B4412, 0x1B4CDE, 0x1B830A, 0xFD7686)
HELD_ADD_RETURNS = tuple(GBA_BASE + call + 5 for call in HELD_ADD_CALLS)


def _filter(mask):
    return _assemble([
        ('ldr', 1, NEW_ITEM_ID), ('h', 0x1A40), ('ldr', 1, LAST_ITEM - NEW_ITEM_ID),
        ('h', 0x4288), ('b', 8, 'keep'), ('h', 0x08C1), ('ldr', 2, mask),
        ('h', 0x5C51, 0x2207, 0x4010, 0x40C1, 0x2001, 0x4008, 0x4770),
        ('label', 'keep'), ('h', 0x2000, 0x4770),
    ])


def bag_program(address, *, rom=None):
    compact = rom is not None and item_numbering.is_compact(rom)
    coin = item_numbering.current_id(rom, bag.COIN) if compact else bag.COIN
    dispatch = ((bag.CHECK_SPACE, ()), (bag.ADD, HELD_ADD_RETURNS))
    first_size, second_size = (len(bag.gate(site, GBA_BASE, discard, coin=coin)) for site, discard in dispatch)
    filter_at = address + first_size + second_size
    mask_at = filter_at + len(_filter(0))
    gates = b''.join(bag.gate(site, filter_at, discard, coin=coin) for site, discard in dispatch)
    return gates + _filter(mask_at) + (COMPACT_MASK if compact else MASK), first_size


def _template(rom):
    at = ITEM_TABLE + VERIFIED_TEMPLATE * ITEM_STRIDE
    return rom.source[at:at + ITEM_STRIDE]


def _default_icon(rom):
    at = ICON_TABLE + VERIFIED_TEMPLATE * 8
    return rom.source[at:at + 8]


def _row(template, ident, description):
    # A legitimate old inventory copy can still be tossed using its original pocket.
    return NAME + struct.pack('<HHBBI', ident, 0, 0, 0, description) + template[24:]


def _tables(rom):
    item, count = item_layout(rom)
    maximum = item_numbering.LAST if item_numbering.is_compact(rom) else LAST_ITEM
    if count < maximum - NEW_ITEM_ID + 1:
        raise RomError('Retirement requires the reviewed appended item range')
    return item, rom.pointer(ICON_REFERENCES[0])


def _validate_rows(rom):
    indirect_start, indirect_end = 0xFD7682, 0xFD76BA
    if (any(rom.read(call, 4) != rom.source[call:call + 4] for call in HELD_ADD_CALLS)
            or rom.read(indirect_start, indirect_end - indirect_start) != rom.source[indirect_start:indirect_end]):
        raise RomError('Legacy held-item return instructions differ')
    items, icons = _tables(rom)
    retired = tuple(range(NEW_ITEM_ID, item_numbering.FIRST)) if item_numbering.is_compact(rom) else RETIRED
    text = rom.pointer(items + retired[0] * ITEM_STRIDE + 20)
    if (text, text + len(DESCRIPTION)) not in rom.allocations or rom.read(text, len(DESCRIPTION)) != DESCRIPTION:
        raise RomError('Retired item description requires its own complete allocation')
    description = GBA_BASE + text
    template, pair = _template(rom), _default_icon(rom)
    for ident in retired:
        if (rom.read(items + ident * ITEM_STRIDE, ITEM_STRIDE) != _row(template, ident, description)
                or rom.read(icons + ident * 8, 8) != pair):
            raise RomError(f'Retired item {ident} row or icon differs')


def validate(project):
    rom = project.rom
    try:
        if all(rom.read(site, 8) == bag.BEFORE for site in bag.HOOKS):
            if item_numbering.is_compact(rom):
                raise RomError('Compact items require the native acquisition filter')
            return []
        _, _, _, scoped = bag._runtime(rom)
        if scoped:
            _validate_rows(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Appended item scope: ' + str(error)}]


def install(project):
    rom = project.rom
    previous, size, _, scoped = bag._runtime(rom)
    if scoped:
        raise RomError('Appended item scope is already installed')
    items, icons = _tables(rom)
    template, pair = _template(rom), _default_icon(rom)
    for ident in RETIRED:
        at = items + ident * ITEM_STRIDE
        row = rom.read(at, ITEM_STRIDE)
        if row[14:16] != struct.pack('<H', ident) or row[18:20] != b'\0\0' or row[24:] != template[24:]:
            raise RomError(f'Item {ident} has active effects or an unexpected identity')
    with rom.transaction('Remove nonbattle and nonevolution appended items from gameplay'):
        rom.release(previous, previous + size)
        at = _allocate_best(rom, len(bag_program(GBA_BASE)[0]), 0, len(rom.data))
        payload, second = bag_program(GBA_BASE + at)
        text = _allocate_best(rom, len(DESCRIPTION), 0, len(rom.data))
        description = GBA_BASE + text
        rom.write(at, payload)
        rom.write(text, DESCRIPTION)
        rom.write(bag.CHECK_SPACE, bag._hook(at))
        rom.write(bag.ADD, bag._hook(at + second))
        for ident in RETIRED:
            rom.write(items + ident * ITEM_STRIDE, _row(template, ident, description))
            rom.write(icons + ident * 8, pair)
        if bag._runtime(rom) != (at, len(payload), second, True):
            raise RomError('Retired item acquisition guard did not resolve')
        _validate_rows(rom)
    return {'removed': len(RETIRED), 'kept': len(KEPT), 'tera_reserved': list(TERA_ITEMS),
            'runtime_bytes': len(payload), 'runtime': at}
