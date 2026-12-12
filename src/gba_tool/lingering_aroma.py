"""Reuse UE55's contact ability replacement for Lingering Aroma."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 343
HOOK, FILTER_HOOK = 0x1D46900, 0x1D46C76
BEFORE, FILTER_BEFORE = bytes.fromhex('a02c00d1'), bytes.fromhex('20f005f9')
# Preserve the original ROM's protection for its unique ability 274.
BLOCKED = (121, 176, 197, 208, 209, 210, 211, 213, 223, 225, 241, 248,
           152, 353, 377, 274)
DESCRIPTION = '接触到它的宝可梦会变成相同的特性。'
THUNK_SIZE, FILTER_SIZE = 52, 66


def code(at, *, legacy=False):
    thunk = struct.pack('<18H4I', 0xB401, 0x4808, 0x4284, 0xD103,
                        0x4807, 0x4686, 0xBC01, 0x4770, 0x2CA0, 0xD103,
                        0x4805, 0x4686, 0xBC01, 0x4770,
                        0x4804, 0x4686, 0xBC01, 0x4770,
                        ABILITY, 0x09D46C63, 0x09D46905, 0x09D46907)
    filter_at = at + THUNK_SIZE
    filter_code = (struct.pack('<7H', 0xB500, 0x4A05, 0x4290, 0xD005, 0x4294, 0xD100, 0x4903)
                   + _bl(filter_at + 14, 0x09D66E84)
                   + struct.pack('<3HII', 0xBD00, 0x2001, 0xBD00, ABILITY, filter_at + 32)
                   + struct.pack('<' + ('16H' if legacy else '17H'), *(BLOCKED[:-1] if legacy else BLOCKED), 0xFFFF))
    assert len(thunk) == THUNK_SIZE and len(filter_code) == FILTER_SIZE - (2 if legacy else 0)
    return thunk + filter_code


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE or rom.source[FILTER_HOOK:FILTER_HOOK + 4] != FILTER_BEFORE:
        raise RomError('Lingering Aroma requires the verified contact dispatcher')
    rom.authorize(HOOK, HOOK + 4, 'UE55 contact ability dispatcher')
    rom.authorize(FILTER_HOOK, FILTER_HOOK + 4, 'UE55 contact ability replacement filter')


def validate(project):
    rom = project.rom
    try:
        hook, other = rom.read(HOOK, 4), rom.read(FILTER_HOOK, 4)
        if hook == BEFORE and other == FILTER_BEFORE:
            return []
        at = _bl_target(GBA_BASE + HOOK, hook) - GBA_BASE
        filter_at = _bl_target(GBA_BASE + FILTER_HOOK, other) - GBA_BASE
        size = THUNK_SIZE + FILTER_SIZE
        legacy = (at, at + size - 2) in rom.allocations
        size -= 2 if legacy else 0
        if filter_at != at + THUNK_SIZE or (at, at + size) not in rom.allocations or rom.read(at, size) != code(GBA_BASE + at, legacy=legacy):
            raise RomError('Lingering Aroma code or hooks differ from their registered allocation')
        if project.ability_addition.record_width != 'added_ids_u16':
            raise RomError('Lingering Aroma requires full-width ability records')
        names = project.ability_addition.layout['names']
        if project.adapter.ability_count <= ABILITY or decode_text(rom.read(names + 13 * ABILITY, 13)) != '甩不掉的气味':
            raise RomError('Lingering Aroma ID 343 is missing or has a different name')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Lingering Aroma description differs from its registered text')
        return ([{'severity': 'warning', 'message': 'Lingering Aroma: older installation does not protect ability 274'}]
                if legacy else [])
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Lingering Aroma: {error}'}]


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or rom.read(HOOK, 4) != BEFORE or rom.read(FILTER_HOOK, 4) != FILTER_BEFORE:
        raise RomError('Lingering Aroma requires the untouched verified hooks')
    if project.ability_addition.record_width != 'added_ids_u16':
        raise RomError('Lingering Aroma requires full-width ability records')
    names = project.ability_addition.layout['names']
    if project.adapter.ability_count <= ABILITY or decode_text(rom.read(names + 13 * ABILITY, 13)) != '甩不掉的气味':
        raise RomError('Lingering Aroma ID 343 is missing or has a different name')
    size = THUNK_SIZE + FILTER_SIZE
    description = encode_text(DESCRIPTION)
    with rom.transaction('Reuse native contact ability for Lingering Aroma'):
        lower, upper = FILTER_HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
        at = None
        pools = [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges
        for start, end in pools:
            cursor = (max(start, lower) + 3) & ~3
            end = min(end, upper)
            for a, b in sorted(rom.allocations) + [(end, end)]:
                if b <= cursor:
                    continue
                if cursor + size <= min(a, end):
                    at = rom.allocate(size, 4, at=cursor)
                    break
                if cursor < b:
                    cursor = (b + 3) & ~3
            if at is not None:
                break
        if at is None:
            raise RomError('No approved space within Thumb branch reach for Lingering Aroma')
        text = rom.allocate(len(description))
        rom.write(at, code(GBA_BASE + at))
        rom.write(text, description)
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + at))
        rom.write(FILTER_HOOK, _bl(GBA_BASE + FILTER_HOOK, GBA_BASE + at + THUNK_SIZE))
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return at
