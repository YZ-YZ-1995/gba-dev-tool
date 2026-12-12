"""Reuse the original -ate type conversion and boost for Dragonize."""
import struct

from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 382
HOOK = 0x1D5B7CE
BEFORE = bytes.fromhex('b62f0ad0')
DESCRIPTION = '一般属性的招式变为龙属性，威力会提高。'
VENEER_SIZE = 12


def veneer(target):
    return struct.pack('<4HI', 0xB408, 0x4B01, 0x4718, 0x46C0, target | 1)


def entry():
    return bytes.fromhex('08bcc046') + code()


def code():
    # Keep the old comparison flags and registers on both native paths.
    words = (0xb401, 0x4809, 0x4287, 0xd104, 0x2410, 0x4808, 0x4686, 0xbc01, 0x4770,
             0x2fb6, 0xd003, 0x4806, 0x4686, 0xbc01, 0x4770, 0x4805, 0x4686, 0xbc01, 0x4770, 0x46c0)
    return struct.pack('<20H4I', *words, ABILITY, 0x09d5b7ef, 0x09d5b7d3, 0x09d5b7e9)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Dragonize requires the verified UE55 conversion path')
    rom.authorize(HOOK, HOOK + 4, 'UE55 Dragonize type conversion')


def validate(project):
    from .ability_summary_text import matches_text
    rom = project.rom
    try:
        raw = rom.read(HOOK, 4)
        if raw == BEFORE:
            return []
        near = _bl_target(GBA_BASE + HOOK, raw) - GBA_BASE
        raw_veneer = rom.read(near, VENEER_SIZE)
        at = struct.unpack('<I', raw_veneer[8:])[0] - GBA_BASE - 1
        if ((near, near + VENEER_SIZE) not in rom.allocations
                or raw_veneer != veneer(GBA_BASE + at)
                or (at, at + len(entry())) not in rom.allocations or rom.read(at, len(entry())) != entry()):
            raise RomError('Dragonize code differs from its registered allocation')
        names = project.ability_addition.layout['names']
        if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '龙皮肤':
            raise RomError('Dragonize ID or full-width ability records are missing')
        descriptions = project.ability_addition.layout['descriptions']
        at = rom.pointer(descriptions + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (at, at + len(expected)) not in rom.allocations or not matches_text(rom, at, expected):
            raise RomError('Dragonize description differs from its registered text')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Dragonize: {error}'}]


def _allocate_best(rom, size, lower, upper):
    slots = []
    for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
        cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
        for a, b in sorted(rom.allocations) + [(end, end)]:
            if b <= cursor:
                continue
            length = min(a, end) - cursor
            if length >= size:
                slots.append((length, cursor))
            cursor = (max(cursor, b) + 3) & ~3
            if cursor >= end:
                break
    if not slots:
        raise RomError('No approved space fits Dragonize')
    return rom.allocate(size, 4, at=min(slots)[1])


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Dragonize requires the untouched conversion hook')
    names = project.ability_addition.layout['names']
    if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '龙皮肤':
        raise RomError('Dragonize ID or full-width ability records are missing')
    with rom.transaction('Reuse native type conversion for Dragonize'):
        lower, upper = HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
        near = _allocate_best(rom, VENEER_SIZE, lower, upper)
        target = _allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(target, entry())
        rom.write(near, veneer(GBA_BASE + target))
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + near))
        description = encode_text(DESCRIPTION)
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return near, target
