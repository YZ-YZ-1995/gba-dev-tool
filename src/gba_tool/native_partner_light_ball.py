"""Use the existing Light Ball multiplier for Partner Pikachu."""

import struct

from .adapters import decode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


PARTNER, ASH_CAP, COSTUME = 1094, 1076, 994
ITEMS, HOLD_EFFECT = (202, 758), 45
SITE = 0x1D5FBE8
BEFORE = bytes.fromhex('214a934202d0214a')
DEPENDENCIES = {
    0x1D5FBDC: bytes.fromhex('58225443204be35a192b05d0'),
    0x1D5FBF0: bytes.fromhex('93422ad18021890123e0'),
    0x1D5FC70: struct.pack('<II', ASH_CAP, COSTUME),
}

# r3 is the actual battler species. Give Ash Cap and Partner an equal
# comparison at the same native instruction that handles Costume Pikachu.
CODE = _assemble([
    ('ldr', 2, COSTUME), ('h', 0x1A99, 0x2900 | (ASH_CAP - COSTUME)), ('b', 0, 'matched'),
    ('h', 0x2900 | (PARTNER - COSTUME)), ('b', 1, 'compare'),
    ('label', 'matched'), ('h', 0x001A),
    ('label', 'compare'), ('ldr', 1, GBA_BASE + SITE + 9), ('h', 0x4708),
])


def _hook(at):
    return struct.pack('<HHI', 0x4A00, 0x4710, GBA_BASE + at + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + 8] != BEFORE
            or any(rom.source[at:at + len(data)] != data for at, data in DEPENDENCIES.items())):
        raise RomError('Partner Light Ball requires the verified native damage branch')
    if not rom._writable(SITE, SITE + 8):
        rom.authorize(SITE, SITE + 8, 'Partner Pikachu Light Ball damage comparison')


def _owner(rom):
    current = rom.read(SITE, 8)
    if current == BEFORE:
        return None
    at = rom.pointer(SITE + 4) - 1
    if (at % 4 or current != _hook(at) or (at, at + len(CODE)) not in rom.allocations
            or rom.read(at, len(CODE)) != CODE
            or any(rom.read(site, len(data)) != data for site, data in DEPENDENCIES.items())):
        raise RomError('The installed Partner Light Ball branch or multiplier differs')
    return at


def validate(project):
    try:
        _owner(project.rom)
    except RomError as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    names = rom.pointer(0x144)
    items, _ = item_layout(rom)
    if (_owner(rom) is not None or decode_text(rom.read(names + PARTNER * 11, 11)) != '搭档皮卡丘'
            or any(rom.read(items + item * ITEM_STRIDE + 18, 1) != bytes((HOLD_EFFECT,)) for item in ITEMS)):
        raise RomError('Partner Pikachu or the existing Light Ball item records differ')
    with rom.transaction('Apply the existing Light Ball damage boost to Partner Pikachu'):
        at = _allocate_best(rom, len(CODE), 0, len(rom.source))
        rom.write(at, CODE)
        rom.write(SITE, _hook(at))
        if _owner(rom) != at:
            raise RomError('The Partner Light Ball branch did not read back')
    return {'species': PARTNER, 'item_ids': ITEMS, 'allocated_bytes': len(CODE)}
