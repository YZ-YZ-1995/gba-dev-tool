"""Composite the Terastal crystal colors on the current battle sprite."""

import struct

from . import native_terastal as state
from .dragonize import _allocate_best
from .native_terastal_selection import BATTLER_SPRITES
from .reference_data import UE55_TYPES
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


HOOK = 0x38AB2
BEFORE = bytes.fromhex('cef769fbcef7b9fc68f081ff')
PAL_TRANSFER_FLAG = 0x02037FDC
OBJ_PALETTE, SPRITE_DATA, FRAME = 0x05000200, 0x02020630, 0x030022E0
WHITE = 0x421
STELLAR = state.STELLAR + 1


def _rgb(r, g, b):
    return r | g << 5 | b << 10


_TONES = {
    'NORMAL': (1, 2, 2), 'FIGHTING': (2, 1, 0), 'FLYING': (1, 2, 2),
    'POISON': (1, 0, 2), 'GROUND': (2, 1, 0), 'ROCK': (2, 2, 0),
    'BUG': (1, 2, 0), 'GHOST': (2, 0, 2), 'STEEL': (1, 2, 2),
    'FIRE': (2, 1, 1), 'WATER': (0, 1, 2), 'GRASS': (1, 2, 0),
    'ELECTRIC': (2, 2, 0), 'PSYCHIC': (2, 0, 1), 'ICE': (1, 2, 2),
    'DRAGON': (1, 0, 2), 'DARK': (0, 1, 2), 'FAIRY': (2, 1, 2),
}
_ACCENT = {UE55_TYPES[name] + 1: _rgb(*rgb) for name, rgb in _TONES.items()}
_REGULAR = tuple(_ACCENT.get(index, _ACCENT[1]) for index in range(STELLAR))
_STELLAR = tuple(_rgb(*rgb) for rgb in ((1, 3, 3), (3, 1, 3), (3, 3, 1), (3, 3, 3)))
_LUT = struct.pack(f'<{len(_REGULAR) + len(_STELLAR)}H', *_REGULAR, *_STELLAR)


def palette_mask(palette, encoded_type, frame, *, soft=False):
    """The same RGB555 projection as the native post-transfer compositor."""
    if encoded_type not in (*_ACCENT, STELLAR):
        raise ValueError('Unknown crystal tint type')
    colors = struct.unpack('<16H', palette)
    projected = [colors[0]]
    for index, color in enumerate(colors[1:]):
        phase = (index + (frame >> 4)) & 3
        if encoded_type == STELLAR:
            accent = _STELLAR[phase]
        else:
            accent = _REGULAR[encoded_type]
            if phase == 0:
                accent = accent + WHITE if soft else accent | WHITE
        if soft:
            rgb = tuple((color >> shift) & 31 for shift in (0, 5, 10))
            sheen = tuple(min(channel + min(channel >> 2, (accent >> shift) & 31), 31)
                          for channel, shift in zip(rgb, (0, 5, 10)))
            projected.append((color & 0x8000) | _rgb(*sheen))
            continue
        if color & 0x7FFF == 0x7FFF:
            projected.append(color)
            continue
        light = min((sum((color >> shift) & 31 for shift in (0, 5, 10))) >> 4, 3)
        neutral = ((color & 0x7BDE) >> 1) + ((color & 0x739C) >> 2)
        projected.append(neutral + light * accent)
    return struct.pack('<16H', *projected)


def _shade(lut):
    # Map the faded display colors while keeping black, white and the transparent index.
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x3402, 0x2500, 0x2900 | STELLAR), ('b', 0, 'phase'),
        ('ldr', 2, lut), ('h', 0x0049, 0x5A55),
        ('label', 'phase'), ('ldr', 2, FRAME), ('h', 0x7816, 0x0936, 0x270F),
        ('label', 'color'), ('h', 0x8820, 0x0441), ('ldr', 2, 0xFFFE0000), ('h', 0x4291), ('b', 0, 'store'),
        ('h', 0x06C1, 0x0EC9, 0x0582, 0x0ED2, 0x1889, 0x0442, 0x0ED2, 0x1889, 0x0909, 0x2903),
        ('b', 9, 'light'), ('h', 0x2103),
        ('label', 'light'), ('h', 0x2303, 0x4033, 0x002A, 0x2D00), ('b', 0, 'stellar'),
        ('h', 0x2B00), ('b', 1, 'tone'), ('ldr', 3, WHITE), ('h', 0x431A), ('b', 14, 'tone'),
        ('label', 'stellar'), ('h', 0x005B), ('ldr', 2, lut + 2 * len(_REGULAR)), ('h', 0x5AD2),
        ('label', 'tone'), ('h', 0x434A),
        ('ldr', 3, 0x7BDE), ('h', 0x4003, 0x085B),
        ('ldr', 1, 0x739C), ('h', 0x4008, 0x0880, 0x18C0, 0x1880),
        ('label', 'store'), ('h', 0x8020, 0x3402, 0x3601, 0x3F01), ('b', 1, 'color'),
        ('h', 0xBDF0),
    ])


def _sheen(lut):
    # Add up to three levels per channel, preserving dark outlines and source contrast.
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x3402, 0x2500, 0x2900 | STELLAR), ('b', 0, 'phase'),
        ('ldr', 2, lut), ('h', 0x0049, 0x5A55),
        ('label', 'phase'), ('ldr', 2, FRAME), ('h', 0x7816, 0x0936, 0x270F),
        ('label', 'color'), ('h', 0x8820, 0x2303, 0x4033, 0x002A, 0x2D00), ('b', 0, 'stellar'),
        ('h', 0x2B00), ('b', 1, 'tone'), ('ldr', 3, WHITE), ('h', 0x18EA), ('b', 14, 'tone'),
        ('label', 'stellar'), ('h', 0x005B), ('ldr', 2, lut + 2 * len(_REGULAR)), ('h', 0x5AD2),
        ('label', 'tone'), ('h', 0xB4F0, 0x2100, 0x2300, 0x241F),
        ('label', 'channel'), ('h', 0x0005, 0x4025, 0x0016, 0x4026, 0x08AF, 0x42BE),
        ('b', 9, 'add'), ('h', 0x003E),
        ('label', 'add'), ('h', 0x19AD, 0x2D1F), ('b', 9, 'merge'), ('h', 0x251F),
        ('label', 'merge'), ('h', 0x409D, 0x4329, 0x0940, 0x0952, 0x3305, 0x2B0F), ('b', 3, 'channel'),
        ('h', 0x03C0, 0x4308, 0xBCF0, 0x8020, 0x3402, 0x3601, 0x3F01), ('b', 1, 'color'),
        ('h', 0xBDF0),
    ])


def _driver(active_type, shade):
    # Mon palettes are reserved 0..3. Read the live sprite bank, never the menu or a freed slot.
    return _assemble([
        ('h', 0xB430), *_call(0x08007188), *_call(0x0800742C), *_call(0x080A19C0),
        ('ldr', 0, PAL_TRANSFER_FLAG), ('h', 0x7800, 0x0600), ('b', 4, 'done'),
        ('h', 0x2400),
        ('label', 'battler'), ('h', 0x0020), *_call(active_type), ('h', 0x2800), ('b', 0, 'next'),
        ('h', 0x2819), ('b', 8, 'next'), ('h', 0x0005),
        ('ldr', 1, BATTLER_SPRITES), ('h', 0x5D09, 0x293F), ('b', 8, 'next'),
        ('h', 0x2244, 0x4351), ('ldr', 2, SPRITE_DATA), ('h', 0x1889, 0x223E, 0x5C8B, 0x07DB),
        ('b', 5, 'next'),
        ('h', 0x880A, 0x0B52, 0x2A00), ('b', 1, 'next'),
        ('h', 0x884A, 0x0B92, 0x2A03), ('b', 1, 'next'),
        ('h', 0x888A, 0x0B12, 0x42A2), ('b', 1, 'next'),
        ('h', 0x0150), ('ldr', 2, OBJ_PALETTE), ('h', 0x1880, 0x0029), *_call(shade),
        ('label', 'next'), ('h', 0x3401, 0x2C04), ('b', 3, 'battler'),
        ('label', 'done'), ('h', 0xBC30), *_jump(GBA_BASE + HOOK + len(BEFORE)),
        ('label', 'call'), ('h', 0x4718),
    ])


def _program(active_type, address, shader=_shade):
    driver_size = len(_driver(active_type, 0))
    shade_size = len(shader(0))
    shade_at = address + driver_size
    return _driver(active_type, shade_at) + shader(shade_at + shade_size) + _LUT


def _hook(at):
    return bytes.fromhex('014b1847c046') + struct.pack('<I', GBA_BASE + at + 1) + bytes.fromhex('c046')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE:
        raise RomError('Crystal artwork requires the verified native battle VBlank transfer')
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'Terastal live battle palette composition')


def _owner(rom):
    raw = rom.read(HOOK, len(BEFORE))
    if raw == BEFORE:
        return None
    at, = struct.unpack_from('<I', raw, 6)
    at -= GBA_BASE + 1
    active_type = state.routes(rom).get('active_type')
    if not active_type or at < 0 or at & 3 or raw != _hook(at):
        raise RomError('Terastal mask hook differs')
    for shader in (_shade, _sheen):
        program = _program(active_type, GBA_BASE + at, shader)
        if (at, at + len(program)) in rom.allocations and rom.read(at, len(program)) == program:
            return at, len(program)
    raise RomError('Terastal mask runtime differs')


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Terastal battle sprite: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    active_type = state.routes(rom).get('active_type')
    if not active_type or _owner(rom):
        raise RomError('Expected unmapped battle palettes and the installed Terastal state')
    with rom.transaction('Composite distinct Terastal and Stellar battle sprite masks'):
        at = _allocate_best(rom, len(_program(active_type, 0)), 0, len(rom.data))
        rom.write(at, _program(active_type, GBA_BASE + at))
        rom.write(HOOK, _hook(at))
        _, size = _owner(rom)
    return {'hook': HOOK, 'runtime': at, 'bytes': size}


def install_next93(project):
    rom = project.rom
    current = _owner(rom)
    if not current:
        raise RomError('The crystal sheen requires the next92 palette compositor')
    at, size = current
    active_type = state.routes(rom)['active_type']
    if rom.read(at, size) != _program(active_type, GBA_BASE + at):
        raise RomError('The crystal sheen is already installed')
    with rom.transaction('Preserve battler colors under a subtle crystal sheen'):
        rom.release(at, at + size)
        size = len(_program(active_type, 0, _sheen))
        at = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(at, _program(active_type, GBA_BASE + at, _sheen))
        rom.write(HOOK, _hook(at))
        assert _owner(rom) == (at, size)
    return {'hook': HOOK, 'runtime': at, 'bytes': size, 'rgb555_max_channel_gain': 3}
