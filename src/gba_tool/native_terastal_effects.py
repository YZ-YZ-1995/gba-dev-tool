"""Play short in-place crystal particles through the native battle animation interpreter."""

import struct

from .dragonize import _allocate_best
from .reference_data import UE55_TYPES
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


LAUNCH = 0x5D9E2
BEFORE = bytes.fromhex('1648291c002246f02ef8')
GENERAL = 0x09D07CE8
ANIMATIONS = (0xFE, 0xFF)
DIAMOND, STARLIGHT = 0x09D080B4, 0x09D08460
ATTACKER, DIAMOND_TAG = 0x02038436, 0x2834
FIND_PALETTE, LOAD_PALETTE, END_VISUAL_TASK = 0x08008804, 0x080A1938, 0x080A3C1C
TYPE_HUES = {
    'NORMAL': (22, 22, 22), 'FIGHTING': (26, 11, 4), 'FLYING': (16, 19, 29),
    'POISON': (22, 6, 26), 'GROUND': (25, 17, 7), 'ROCK': (24, 21, 10),
    'BUG': (21, 27, 5), 'GHOST': (13, 8, 26), 'STEEL': (16, 23, 24),
    'FIRE': (31, 8, 3), 'WATER': (5, 17, 31), 'GRASS': (6, 26, 9),
    'ELECTRIC': (31, 25, 3), 'PSYCHIC': (30, 8, 17), 'ICE': (8, 26, 29),
    'DRAGON': (10, 15, 31), 'DARK': (16, 12, 20), 'FAIRY': (31, 12, 24),
}


def _facets(hue):
    shades = (tuple(max(0, value - 3) for value in hue), hue,
              tuple(value + (31 - value) // 3 for value in hue))
    return struct.pack('<3H', *(r | g << 5 | b << 10 for r, g, b in shades))


_FACETS = {UE55_TYPES[name] + 1: _facets(hue) for name, hue in TYPE_HUES.items()}
FAIRY = UE55_TYPES['FAIRY'] + 1
PALETTES = _FACETS[FAIRY] + b''.join(_FACETS.get(index, _FACETS[1]) for index in range(1, 19))


def _particle(template, *args):
    return struct.pack(f'<BIBB{len(args)}h', 2, template, 2, len(args), *args)


DIAMONDS = (b'\x00\x34\x28'
            + _particle(DIAMOND, -29, -10, 15) + _particle(DIAMOND, 28, -18, 15) + b'\x04\x06'
            + _particle(DIAMOND, -15, -30, 18) + _particle(DIAMOND, 17, -31, 18) + b'\x05')
RAINBOW = (b'\x00\x4c\x28'
           + _particle(STARLIGHT, 0, -22, 14, 2) + _particle(STARLIGHT, 0, 23, 12, 3) + b'\x04\x08'
           + _particle(STARLIGHT, 0, -12, 15, 3) + _particle(STARLIGHT, 0, 14, 3, 2) + b'\x04\x08'
           + _particle(STARLIGHT, 0, 1, 4, 3) + b'\x05')
STELLAR_SCRIPT = DIAMONDS + b'\x04\x04' + RAINBOW + b'\x08'


def _dispatch(table):
    # r5 holds the animation ID. The original controller still owns the wait task and cleanup.
    return _assemble([
        ('h', 0x2DFE), ('b', 3, 'stock'), ('ldr', 0, table), ('h', 0x21FE, 0x1A69), ('b', 14, 'launch'),
        ('label', 'stock'), ('ldr', 0, GENERAL), ('h', 0x0029),
        ('label', 'launch'), ('h', 0x2200), *_call(0x080A3A48), *_jump(GBA_BASE + LAUNCH + len(BEFORE)),
        ('label', 'call'), ('h', 0x4718),
    ])


def _tint(active_type, palettes):
    # The sprite's three colored facets occupy palette entries 9–11. Leave the pale glint intact.
    return _assemble([
        ('h', 0xB530, 0x0004), ('ldr', 0, ATTACKER), ('h', 0x7800), *_call(active_type),
        ('h', 0x2800), ('b', 0, 'done'), ('h', 0x2800 | FAIRY), ('b', 1, 'lookup'), ('h', 0x2000),
        ('label', 'lookup'), ('h', 0x2812), ('b', 8, 'done'),
        ('h', 0x0045, 0x182D, 0x006D), ('ldr', 0, DIAMOND_TAG), *_call(FIND_PALETTE),
        ('h', 0x280F), ('b', 8, 'done'), ('h', 0x2804), ('b', 3, 'done'),
        ('h', 0x0101), ('ldr', 2, 0x109), ('h', 0x1889), ('ldr', 0, palettes),
        ('h', 0x1940, 0x2206), *_call(LOAD_PALETTE),
        ('label', 'done'), ('h', 0x0020), *_call(END_VISUAL_TASK), ('h', 0xBD30),
        ('label', 'call'), ('h', 0x4718),
    ])


def _program(address, active_type):
    tint = address + len(_dispatch(0))
    table = tint + len(_tint(active_type, 0))
    scripts = table + 8
    ordinary = DIAMONDS[:3] + struct.pack('<BIBB', 3, tint | 1, 5, 0) + DIAMONDS[3:] + b'\x08'
    stellar = scripts + len(ordinary)
    padding = (stellar + len(STELLAR_SCRIPT)) & 1
    palettes = stellar + len(STELLAR_SCRIPT) + padding
    return (_dispatch(table) + _tint(active_type, palettes) + struct.pack('<II', scripts, stellar)
            + ordinary + STELLAR_SCRIPT + bytes(padding) + PALETTES)


def _hook(at):
    return bytes.fromhex('014b1847c046') + struct.pack('<I', GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[LAUNCH:LAUNCH + len(BEFORE)] != BEFORE:
        raise RomError('Crystal particles require the verified battle animation controller')
    if not rom._writable(LAUNCH, LAUNCH + len(BEFORE)):
        rom.authorize(LAUNCH, LAUNCH + len(BEFORE), 'Launch in-place crystal particle animations')


def owner(rom, active_type=0):
    raw = rom.read(LAUNCH, len(BEFORE))
    if raw == BEFORE:
        return None
    at = struct.unpack_from('<I', raw, 6)[0] - GBA_BASE - 1
    if at < 0 or at & 3 or raw != _hook(at):
        raise RomError('Crystal particle launch hook differs')
    program = _program(GBA_BASE + at, active_type)
    if (at, at + len(program)) not in rom.allocations or rom.read(at, len(program)) != program:
        raise RomError('Crystal particle runtime differs')
    return at


def install(rom, active_type):
    if owner(rom, active_type) is not None:
        raise RomError('Crystal particles are already installed')
    size = len(_program(0, active_type))
    at = _allocate_best(rom, size, 0, len(rom.data))
    rom.write(at, _program(GBA_BASE + at, active_type))
    rom.write(LAUNCH, _hook(at))
    return {'hook': LAUNCH, 'runtime': at, 'bytes': size, 'ordinary_type_palettes': len(TYPE_HUES)}
