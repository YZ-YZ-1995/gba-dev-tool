"""Route Ruination through the native Super Fang fixed-damage calculation."""

import struct

from .rocky_payload import _bl, _bl_target
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

HOOK = 0x1D63DF6
BEFORE = bytes.fromhex('952b5cd0')
MOVE = 964
SIZE = 36
PATH_START = 0x1D63DD0
PATH_END = 0x1D63F1C


def code():
    # Keep the original comparison flags for the following conditional branch.
    return struct.pack('<12H3I', 0x21f1, 0x0089, 0x428b, 0xd101,
                       0x4903, 0x4708, 0x2b95, 0xd001,
                       0x4902, 0x4708, 0x4902, 0x4708,
                       0x09d63e51, 0x09d63dfb, 0x09d63eb5)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Ruination requires the verified fixed-damage branch')
    rom.authorize(HOOK, HOOK + 4, 'UE55 fixed-damage branch')


def active(project):
    rom = project.rom
    if (rom.read(PATH_START, HOOK - PATH_START) != rom.source[PATH_START:HOOK]
            or rom.read(HOOK + 4, PATH_END - HOOK - 4) != rom.source[HOOK + 4:PATH_END]):
        raise RomError('Ruination fixed-damage calculation has changed')
    raw = rom.read(HOOK, 4)
    if raw == BEFORE:
        return False
    at = _bl_target(HOOK, raw)
    if (at, at + SIZE) not in rom.allocations or rom.read(at, SIZE) != code():
        raise RomError('Ruination fixed-damage wrapper is invalid')
    return True


def validate(project):
    try:
        active(project)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Ruination: {error}'}]


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or rom.read(HOOK, 4) != BEFORE:
        raise RomError('Ruination requires the untouched fixed-damage branch')
    lower, upper = HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
    for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
        cursor = (max(start, lower) + 3) & ~3
        end = min(end, upper)
        for a, b in sorted(rom.allocations) + [(end, end)]:
            if b <= cursor:
                continue
            if cursor + SIZE <= min(a, end):
                while (cursor + SIZE <= min(a, end)
                       and any(rom.data.find(struct.pack('<I', 0x08000000 + cursor + offset)) >= 0
                               for offset in range(SIZE))):
                    cursor += 4
                if cursor + SIZE > min(a, end):
                    continue
                rom.allocate(SIZE, 4, at=cursor)
                rom.write(cursor, code())
                rom.write(HOOK, _bl(HOOK, cursor))
                if not active(project):
                    raise RomError('Ruination wrapper could not be verified')
                return cursor
            if cursor < b:
                cursor = (b + 3) & ~3
    raise RomError('No approved space within Thumb branch reach for Ruination')

