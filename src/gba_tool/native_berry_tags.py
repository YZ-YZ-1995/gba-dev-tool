"""Show native Berry Tags only when a berry has Tag data and artwork."""

import struct

from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


MENU, OPEN, ADJACENT, SCROLL = 0x1AC9FC, 0x177C24, 0x1786D8, 0x17878E
LIMIT = 0x1786D0
LAST_SLOT = 49
EXPANDED_LIMIT = struct.pack('<H', 0x2800 | LAST_SLOT)
BEFORE = {
    MENU: bytes.fromhex('0f48016882200001'),
    OPEN: bytes.fromhex('69f7e0fe'),
    ADJACENT: bytes.fromhex('04205ef71bfc0004'),
    SCROLL: bytes.fromhex('69f72bf9'),
    LIMIT: bytes.fromhex('2d28'),
}
MENU_POINTER, SELECTED_ITEM = 0x0203CE54, 0x0203CE7C
TAG_ACTIONS, ORDINARY_ACTIONS = 0x0861403C, 0x0861403E
GET_BAG_ITEM, MOVE_BAG_CURSOR = 0x080D6F14, 0x08178728


def _menu(tag_number):
    return _assemble([
        ('ldr', 0, SELECTED_ITEM), ('h', 0x8800), *_call(tag_number),
        ('h', 0x2800), ('b', 0, 'without_tag'),
        ('ldr', 3, TAG_ACTIONS), ('h', 0x2006), ('b', 14, 'publish'),
        ('label', 'without_tag'), ('ldr', 3, ORDINARY_ACTIONS), ('h', 0x2004),
        ('label', 'publish'), ('ldr', 1, MENU_POINTER), ('h', 0x6809), ('ldr', 2, 0x820),
        ('h', 0x508B, 0x3208, 0x5488), ('ldr', 3, 0x081ACA13),
        ('label', 'call'), ('h', 0x4718),
    ])


def _adjacent(tag_number):
    return _assemble([
        ('h', 0x2004), *_call(GET_BAG_ITEM), *_call(tag_number),
        ('h', 0x2800), ('b', 0, 'invalid'), ('h', 0x2E00), ('b', 10, 'forward'),
        ('ldr', 3, 0x081786E9), ('h', 0x4718),
        ('label', 'invalid'), ('ldr', 3, 0x08178719), ('h', 0x4718),
        ('label', 'forward'), ('ldr', 3, 0x081786F5), ('label', 'call'), ('h', 0x4718),
    ])


def _adjacent_next94(tag_number):
    # Scan the occupied rows first so a failed search leaves the Bag cursor in place.
    return _assemble([
        ('h', 0xB4A0, 0x000D, 0x2700),
        ('label', 'scan'), ('h', 0x2004, 0x0029), *_call(GET_BAG_ITEM),
        ('h', 0x2800), ('b', 0, 'invalid'), *_call(tag_number),
        ('h', 0x2800), ('b', 1, 'advance'),
        ('h', 0x3701, 0x19AD, 0x2D00 | LAST_SLOT), ('b', 9, 'scan'), ('b', 14, 'invalid'),
        ('label', 'advance'), ('h', 0x2F00), ('b', 0, 'found'),
        # The native animation still takes the final one-row step.
        ('label', 'skip'), ('h', 0x0030), *_call(MOVE_BAG_CURSOR),
        ('h', 0x3F01), ('b', 1, 'skip'),
        ('label', 'found'), ('h', 0xBCA0, 0x2E00), ('b', 10, 'forward'),
        ('ldr', 3, 0x081786E9), ('h', 0x4718),
        ('label', 'invalid'), ('h', 0xBCA0), ('ldr', 3, 0x08178719), ('h', 0x4718),
        ('label', 'forward'), ('ldr', 3, 0x081786F5), ('label', 'call'), ('h', 0x4718),
    ])


def _tag_number():
    # Native data numbers 1–43 and the Wood, Sitrus and Aspear aliases.
    return _assemble([
        ('h', 0x3885, 0x282A), ('b', 9, 'legacy'), ('ldr', 1, 762 - 133),
        ('h', 0x1A40, 0x2802), ('b', 8, 'unsupported'),
        ('h', 0x00C0), ('ldr', 1, 9 | 10 << 8 | 14 << 16), ('h', 0x40C1, 0x0608, 0x0E00, 0x4770),
        ('label', 'legacy'), ('h', 0x3001, 0x4770),
        ('label', 'unsupported'), ('h', 0x2000, 0x4770),
    ])


def _jump(target):
    return struct.pack('<HHI', 0x4B00, 0x4718, target | 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + len(original)] != original
                                            for site, original in BEFORE.items()):
        raise RomError('Berry Tags require the native Bag actions and navigation')
    for site, original in BEFORE.items():
        if not rom._writable(site, site + len(original)):
            rom.authorize(site, site + len(original), 'Native Berry Tag availability')


def _owner(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return None
    number = _tag_number()
    entry = rom.pointer(MENU + 4) - 1 - len(number)
    address = GBA_BASE + entry
    menu = _menu(address)
    adjacent = rom.pointer(ADJACENT + 4) - 1
    old_adjacent = entry + len(number) + len(menu)
    runtime = number + menu + _adjacent(address)
    veneer = _bl_target(GBA_BASE + OPEN, rom.read(OPEN, 4)) - GBA_BASE
    if (entry & 3 or (entry, entry + len(runtime)) not in rom.allocations
            or rom.read(entry, len(runtime)) != runtime
            or rom.read(MENU, 8) != _jump(address + len(number))
            or veneer & 3 or (veneer, veneer + 8) not in rom.allocations
            or rom.read(veneer, 8) != _jump(address)
            or rom.read(SCROLL, 4) != _bl(GBA_BASE + SCROLL, GBA_BASE + veneer)
            or rom.read(ADJACENT, 8) != _jump(GBA_BASE + adjacent)
            or rom.read(LIMIT, 2) != EXPANDED_LIMIT):
        raise RomError('Berry Tag hooks or runtime differ')
    upgraded = adjacent != old_adjacent
    if upgraded:
        code = _adjacent_next94(address)
        if (adjacent & 3 or (adjacent, adjacent + len(code)) not in rom.allocations
                or rom.read(adjacent, len(code)) != code):
            raise RomError('Berry Tag navigation runtime differs')
    return address, upgraded


def validate(project):
    if project.rom.sha256 != VERIFIED_SHA256:
        return []
    try:
        _owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Berry Tags: {error}'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(site, len(original)) != original for site, original in BEFORE.items()):
        raise RomError('Berry Tags require unpatched Bag action and navigation hooks')
    number = _tag_number()
    size = len(number) + len(_menu(0)) + len(_adjacent(0))
    with rom.transaction('Avoid unavailable Berry Tags and restore native tag aliases'):
        veneer = _allocate_best(rom, 8, 0, OPEN + 4 + (1 << 22))
        at = _allocate_best(rom, size, 0, len(rom.data))
        entry = GBA_BASE + at
        menu = _menu(entry)
        rom.write(at, number + menu + _adjacent(entry))
        rom.write(veneer, _jump(entry))
        rom.write(MENU, _jump(entry + len(number)))
        rom.write(ADJACENT, _jump(entry + len(number) + len(menu)))
        for site in (OPEN, SCROLL):
            rom.write(site, _bl(GBA_BASE + site, GBA_BASE + veneer))
        rom.write(LIMIT, EXPANDED_LIMIT)
        _owner(rom)
    return {'runtime': at, 'veneer': veneer, 'bytes': size + 8, 'aliases': {762: 9, 763: 10, 764: 14},
            'unsupported_actions_hidden': True}


def install_next94(project):
    rom = project.rom
    authorize(rom)
    owner = _owner(rom)
    if not owner or owner[1]:
        raise RomError('Berry Tag navigation requires the next93 hooks')
    code = _adjacent_next94(owner[0])
    with rom.transaction('Skip berries without tags while browsing Berry Tags'):
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        rom.write(ADJACENT, _jump(GBA_BASE + at))
        if _owner(rom) != (owner[0], True):
            raise RomError('Berry Tag navigation did not validate')
    return {'hook': ADJACENT, 'runtime': at, 'bytes': len(code), 'last_pocket_slot': LAST_SLOT}
