"""Let Seed Sower replace a different existing terrain before native setup."""
import struct

from .rom import GBA_BASE, RomError
from .rocky_payload import _bl, _bl_target
from . import seed_sower


def code(old):
    words = [0xB407, 0, 0x4284, 0, 0, 0x6809, 0x31D5,
             0x780A, 0x201E, 0x4010, 0x280A, 0,
             0x201E, 0x4382, 0x700A, 0xBC07, 0xB401, 0,
             0xB402, 0, 0x468E, 0xBC02, 0x4770, 0x46C0]
    for pos, cond in ((3, 1), (11, 0)):
        delta = 15 * 2 - (pos * 2 + 4)
        words[pos] = 0xD000 | cond << 8 | ((delta // 2) & 0xff)
    data = bytearray(struct.pack('<%dH' % len(words), *words))
    for pos, reg, value in ((1, 0, seed_sower.ABILITY), (4, 1, 0x02024218),
                            (17, 0, seed_sower.ABILITY), (19, 1, old + 4 | 1)):
        offset = len(data) - ((pos * 2 + 4) & ~3)
        struct.pack_into('<H', data, pos * 2, 0x4800 | reg << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def validate_extension(rom, at, expected):
    """Validate the original wrapper or its optional terrain replacement extension."""
    start = at + 4
    raw = rom.read(start, 4)
    if raw == expected[4:8]:
        return False
    target = _bl_target(GBA_BASE + start, raw) - GBA_BASE
    payload = code(GBA_BASE + start)
    if ((target, target + len(payload)) not in rom.allocations
            or rom.read(target, len(payload)) != payload):
        raise RomError('Seed Sower terrain extension differs from its registered code')
    return True


def install(project):
    rom = project.rom
    if seed_sower.validate(project):
        raise RomError('Seed Sower must be valid before installing terrain replacement')
    near = _bl_target(GBA_BASE + seed_sower.HOOK, rom.read(seed_sower.HOOK, 4)) - GBA_BASE
    at = struct.unpack('<I', rom.read(near + 4, 4))[0] - GBA_BASE - 1
    expected = seed_sower.entry(GBA_BASE + at)
    if rom.read(at, len(expected)) != expected:
        raise RomError('Seed Sower is absent or terrain replacement is already installed')
    old = at + 4
    payload = code(GBA_BASE + old)
    lower, upper = old + 4 - (1 << 22), old + 4 + (1 << 22)
    with rom.transaction('Allow Seed Sower to replace existing terrain'):
        target = None
        for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
            cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
            for a, b in sorted(rom.allocations) + [(end, end)]:
                if b <= cursor:
                    continue
                if cursor + len(payload) <= min(a, end):
                    target = rom.allocate(len(payload), 4, at=cursor)
                    break
                cursor = (max(cursor, b) + 3) & ~3
            if target is not None:
                break
        if target is None:
            raise RomError('No approved space within Thumb branch reach for Seed Sower')
        rom.write(target, payload)
        rom.write(old, _bl(GBA_BASE + old, GBA_BASE + target))
        issues = seed_sower.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return target
