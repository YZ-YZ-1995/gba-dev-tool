"""Reuse the native hit dispatcher and Grassy Surge for Seed Sower."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 344
HOOK = 0x1D469A4
BEFORE = bytes.fromhex('f52c00d1')
DESCRIPTION = '受到攻击时会布下青草场地。'
VENEER_SIZE = 8


def veneer(target):
    return struct.pack('<HHI', 0x4800, 0x4700, target | 1)


def entry(at):
    # The native dispatcher already saved r0 at sp+0x18 before reaching this hook.
    return struct.pack('<HH', 0x9806, 0x46C0) + code(at + 4)


def code(at):
    words = [0xB401, 0, 0x4284, 0xD105, 0xBC01,
             0xB401, 0, 0x4686, 0xBC01, 0x4770,
             0xBC01, 0x2CF5, 0xD104,
             0xB401, 0, 0x4686, 0xBC01, 0x4770,
             0xB401, 0, 0x4686, 0xBC01, 0x4770, 0x46C0]
    values = (ABILITY, 0x09D4816B, 0x09D469A9, 0x09D469AB)
    for index, literal in ((1, 0), (6, 1), (14, 2), (19, 3)):
        offset = 48 + literal * 4 - ((index * 2 + 4) & ~3)
        words[index] = 0x4800 | offset // 4
    return struct.pack('<24H4I', *words, *values)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Seed Sower requires the verified hit-dispatch instructions')
    rom.authorize(HOOK, HOOK + 4, 'UE55 Seed Sower hit dispatch')


def validate(project):
    rom = project.rom
    try:
        hook = rom.read(HOOK, 4)
        if hook == BEFORE:
            return []
        near = _bl_target(GBA_BASE + HOOK, hook) - GBA_BASE
        raw = rom.read(near, VENEER_SIZE)
        at = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
        expected = entry(GBA_BASE + at)
        from .seed_sower_terrain import validate_extension
        extended = validate_extension(rom, at, expected)
        actual = rom.read(at, len(expected))
        if ((near, near + VENEER_SIZE) not in rom.allocations or raw != veneer(GBA_BASE + at)
                or (at, at + len(expected)) not in rom.allocations
                or (actual[:4] + expected[4:8] + actual[8:] if extended else actual) != expected):
            raise RomError('Seed Sower code differs from its registered allocation')
        names = project.ability_addition.layout['names']
        if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '掉出种子':
            raise RomError('Seed Sower ID or full-width records are missing')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Seed Sower description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Seed Sower: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Seed Sower requires untouched hit dispatch')
    names = project.ability_addition.layout['names']
    if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '掉出种子':
        raise RomError('Seed Sower ID or full-width records are missing')
    data = entry(GBA_BASE)
    with rom.transaction('Reuse native Grassy Surge for Seed Sower'):
        lower, upper = HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
        at = None
        for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
            cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
            for a, b in sorted(rom.allocations) + [(end, end)]:
                if b <= cursor:
                    continue
                if cursor + VENEER_SIZE <= min(a, end):
                    at = rom.allocate(VENEER_SIZE, 4, at=cursor)
                    break
                cursor = (max(cursor, b) + 3) & ~3
            if at is not None:
                break
        if at is None:
            raise RomError('No approved space within Thumb branch reach for Seed Sower')
        target = rom.allocate(len(data), 4)
        rom.write(target, entry(GBA_BASE + target))
        rom.write(at, veneer(GBA_BASE + target))
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + at))
        text = encode_text(DESCRIPTION)
        text_at = rom.allocate(len(text))
        rom.write(text_at, text)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return at
