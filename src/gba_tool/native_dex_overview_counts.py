"""Count the expanded National Pokédex and render its overview totals."""

import struct

from . import native_dex_entries, native_dex_legacy_flags
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


COUNTER, LIMIT, COUNTER_END = 0xC07F4, 0xC080C, 0xC0842
OLD_LIMIT = struct.pack('<I', 959)
NEW_LIMIT = struct.pack('<I', native_dex_entries.LAST - 1)
DEX_VIEW, SPRITES = 0x02039B4C, 0x02020630
DIGITS = 0x0855D23C
DIVIDE, CREATE_SPRITE, ANIMATE = 0x082E7B68, 0x08006DF4, 0x080081A8
ROWS = (
    (0xBE0CC, 0xBE128, 0x61A, 55, bytes.fromhex(
        '281c28213722012348f78efe0006070e0d4800680d4940180088642129f23efd0004050c3801c019')),
    (0xBE2D8, 0xBE334, 0x61C, 91, bytes.fromhex(
        '281c28215b22012348f788fd0006070e0d4800680d4940180088642129f238fc0004050c3801c019')),
)


def _renderer():
    # Keep the original tens and ones; r8 tells the tens renderer when to show a zero.
    return _assemble([
        ('h', 0xB530, 0x000D, 0x2164), *_call(DIVIDE),
        ('h', 0x0004, 0x2C0A), ('b', 3, 'ordinary'),
        ('h', 0x3C0A, 0x2001, 0x2120, 0x002A), ('bl', 'sprite'), ('b', 14, 'hundreds'),
        ('label', 'ordinary'), ('h', 0x2C00), ('b', 0, 'done'),
        ('label', 'hundreds'), ('h', 0x2001, 0x4680, 0x0020, 0x2128, 0x002A), ('bl', 'sprite'),
        ('label', 'done'), ('h', 0xBD30),
        # r0=digit, r1=x, r2=y. Keep r3 free for CreateSprite's priority argument.
        ('label', 'sprite'), ('h', 0xB510, 0x0004), ('ldr', 3, CREATE_SPRITE | 1),
        ('h', 0x469C), ('ldr', 0, DIGITS), ('h', 0x2301), ('bl', 'create'),
        ('h', 0x2840), ('b', 2, 'sprite_done'),
        ('h', 0x2144, 0x4348), ('ldr', 1, SPRITES), ('h', 0x1840, 0x0021), *_call(ANIMATE),
        ('label', 'sprite_done'), ('h', 0xBD10),
        ('label', 'create'), ('h', 0x4760),
        ('label', 'call'), ('h', 0x4718),
    ])


def _redirect(target, resume, field, y):
    return _assemble([
        ('ldr', 0, DEX_VIEW), ('h', 0x6800), ('ldr', 2, field), ('h', 0x5A80, 0x2100 | y),
        *_call(target), ('ldr', 3, GBA_BASE + resume + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _counter_matches(rom, literal):
    expected = rom.source[COUNTER:LIMIT] + literal + rom.source[LIMIT + 4:COUNTER_END]
    return rom.read(COUNTER, len(expected)) == expected


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[LIMIT:LIMIT + 4] != OLD_LIMIT
            or any(rom.source[site:site + len(before)] != before
                   or len(_redirect(GBA_BASE, resume, field, y)) != len(before)
                   for site, resume, field, y, before in ROWS)):
        raise RomError('National Pokédex totals require the verified native overview')
    for site, size in ((LIMIT, 4), *((row[0], len(row[4])) for row in ROWS)):
        if not rom._writable(site, site + size):
            rom.authorize(site, site + size, 'National Pokédex overview totals')


def validate(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        return []
    raw = [rom.read(site, len(before)) for site, _, _, _, before in ROWS]
    if raw == [row[4] for row in ROWS] and rom.read(LIMIT, 4) == OLD_LIMIT:
        return []
    first = ROWS[0]
    literal = _redirect(GBA_BASE, *first[1:4]).index(struct.pack('<I', GBA_BASE + 1))
    target = struct.unpack_from('<I', raw[0], literal)[0] - GBA_BASE - 1
    code = _renderer()
    if (not native_dex_legacy_flags.active(rom) or not _counter_matches(rom, NEW_LIMIT)
            or (target, target + len(code)) not in rom.allocations or rom.read(target, len(code)) != code
            or any(value != _redirect(GBA_BASE + target, resume, field, y)
                   for value, (_, resume, field, y, _) in zip(raw, ROWS, strict=True))):
        return [{'severity': 'error', 'message': 'National Pokédex overview count or renderer differs'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if (not native_dex_legacy_flags.active(rom) or not _counter_matches(rom, OLD_LIMIT)
            or any(rom.read(site, len(before)) != before for site, _, _, _, before in ROWS)):
        raise RomError('National Pokédex totals require independent flags and untouched overview renderers')
    code = _renderer()
    with rom.transaction('Count and render all 1025 National Pokédex numbers'):
        target = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(target, code)
        rom.write(LIMIT, NEW_LIMIT)
        for site, resume, field, y, _ in ROWS:
            rom.write(site, _redirect(GBA_BASE + target, resume, field, y))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'national_count_limit': native_dex_entries.LAST, 'digits': 4,
            'runtime': target, 'allocated_bytes': len(code)}
