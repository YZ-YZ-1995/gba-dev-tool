"""Small prototype to extend the existing Sheer Force lookup by one move."""

import struct

from .rocky_payload import _bl, _bl_target
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

HOOK = 0x1D5F1BA
LOOKUP = 0x1D5F040
SIZE = 24
MOVE = 1006
BEFORE = bytes.fromhex("fff741ff")


def code(at, move):
    if at % 4 or not 1 <= move <= 1029:
        raise ValueError("Hook requires an aligned address and a valid move ID")
    prefix = struct.pack("<4H", 0xB500, 0x4A04, 0x4290, 0xD003)
    call = _bl(at + 8, LOOKUP)
    result = prefix + call + struct.pack("<4HI", 0xBD00, 0x46C0, 0x2001, 0xBD00, move)
    assert len(result) == SIZE
    return result


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError("Malignant Chain requires the verified Sheer Force lookup")
    rom.authorize(HOOK, HOOK + 4, "UE55 Sheer Force lookup call")


def active(project):
    rom = project.rom
    raw = rom.read(HOOK, 4)
    if raw == BEFORE:
        return False
    at = _bl_target(HOOK, raw)
    if (at, at + SIZE) not in rom.allocations or rom.read(at, SIZE) != code(at, MOVE):
        raise RomError("Malignant Chain Sheer Force wrapper is invalid")
    return True


def validate(project):
    try:
        active(project)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{"severity": "error", "message": f"Malignant Chain: {error}"}]


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or rom.read(HOOK, 4) != BEFORE:
        raise RomError("Malignant Chain requires the untouched Sheer Force call")
    lower, upper = HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
    for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
        cursor = (max(start, lower) + 3) & ~3
        end = min(end, upper)
        for a, b in sorted(rom.allocations) + [(end, end)]:
            if b <= cursor:
                continue
            if cursor + SIZE <= min(a, end):
                at = rom.allocate(SIZE, 4, at=cursor)
                rom.write(at, code(at, MOVE))
                rom.write(HOOK, _bl(HOOK, at))
                if not active(project):
                    raise RomError("Malignant Chain wrapper could not be verified")
                return at
            if cursor < b:
                cursor = (b + 3) & ~3
    raise RomError("No approved space within Thumb branch reach for Malignant Chain")
