"""Animate the party's existing static icon pixels through their OAM positions."""

import struct

from .compressed_static_icons import _bl, runtime as compressed_icons
from .dragonize import _allocate_best
from .rocky_payload import _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


CALLS = (0x1B5BE0, 0x1B5C0A)
NATIVE_UPDATE = 0xD30DC
VBLANK_COUNTER = 0x030022E0
BEFORE = {site: _bl(site, NATIVE_UPDATE) for site in CALLS}
TRAMPOLINE_SIZE = 16

# A/B and C/D mirror pointers denote static icons. Leave stock frame animation
# to its original callback. Return zero for static icons so the selected party
# callback keeps the position we set. Fainted icons keep the position set by the UI.
CODE = _assemble([
    ('h', 0x68C1, 0x0E49, 0x2905), ('b', 3, 'stock'),
    ('h', 0x212A, 0x5C43, 0x2B04), ('b', 0, 'still'),
    ('ldr', 1, VBLANK_COUNTER), ('h', 0x680B, 0x06DB, 0x179B, 0x84C3),
    ('label', 'still'), ('h', 0x2000, 0x4770),
    ('label', 'stock'), ('h', 0x4710),
])


def _trampoline(at):
    return struct.pack('<4H2I', 0x4B01, 0x4A02, 0x4718, 0x46C0,
                       GBA_BASE + at + 1, GBA_BASE + NATIVE_UPDATE + 1)


def _clock_intact(data):
    return (data[0x758:0x760] == bytes.fromhex('2148016a01310162')
            and data[0x7E0:0x7E4] == struct.pack('<I', VBLANK_COUNTER - 0x20))


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or not _clock_intact(rom.source)
            or any(rom.source[site:site + 4] != before for site, before in BEFORE.items())):
        raise RomError('Party icon motion requires the verified native callback and VBlank counter')
    for site in CALLS:
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Native party icon callback')


def _owner(rom):
    current = {site: rom.read(site, 4) for site in CALLS}
    if current == BEFORE:
        return None
    trampoline = _bl_target(CALLS[0], current[CALLS[0]])
    if (trampoline % 4 or (trampoline, trampoline + TRAMPOLINE_SIZE) not in rom.allocations
            or any(_bl_target(site, data) != trampoline for site, data in current.items())):
        raise RomError('Party icon callbacks do not share one owned trampoline')
    offset = rom.pointer(trampoline + 8) - 1
    if (rom.read(trampoline, TRAMPOLINE_SIZE) != _trampoline(offset)
            or offset % 4 or (offset, offset + len(CODE)) not in rom.allocations
            or rom.read(offset, len(CODE)) != CODE or not _clock_intact(rom.data)):
        raise RomError('Party icon callback, timer, or owned code differs')
    return trampoline, offset


def validate(project):
    try:
        _owner(project.rom)
    except RomError as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if _owner(rom) is not None or compressed_icons(rom) is None or not _clock_intact(rom.data):
        raise RomError('Party icon motion requires the installed static icon readers and original callback')
    with rom.transaction('Animate static species icons in the party menu'):
        near = _allocate_best(rom, TRAMPOLINE_SIZE, CALLS[-1] + 4 - (1 << 22), CALLS[0] + 4 + (1 << 22))
        offset = _allocate_best(rom, len(CODE), 0, len(rom.data))
        rom.write(near, _trampoline(offset))
        rom.write(offset, CODE)
        for site in CALLS:
            rom.write(site, _bl(site, near))
        if _owner(rom) != (near, offset):
            raise RomError('Party icon motion installation did not read back')
    return {'callbacks': CALLS, 'trampoline': near, 'code': offset,
            'allocated_bytes': len(CODE) + TRAMPOLINE_SIZE,
            'graphics_bytes_added': 0}
