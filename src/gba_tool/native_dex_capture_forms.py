"""Show the actual saved form on the native first-catch Pokédex page."""

import struct

from . import native_ogerpon_mask_art as art
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


PORTRAIT, EXIT = 0xBFFB4, 0xC019C
BEFORE = {PORTRAIT: bytes.fromhex('041c2406240e0e48'), EXIT: bytes.fromhex('2409aef7cffa2401')}
DEPENDENCIES = ((0xBFFA8, PORTRAIT), (PORTRAIT + 8, 0xBFFDE), (0xC0174, EXIT),
                (EXIT + 8, 0xC01B4), (0xC0E9C, 0xC0EF4))
ENEMY_PARTY, SPRITES = 0x02024744, 0x02020630
GET_PALETTE, LOAD_PALETTE = 0x0806E740, 0x080A18F4
MAGIC = b'DEXFORM1'
SELECTOR = art._seed(0x08000000).index(struct.pack('<I', 0x08000001))
DECOMPRESS = len(art._seed(0)) + len(art.MAGIC) + 4 * art.PARTS.index('decompress')


def _read_form():
    # The native capture script registers species from this same wild record.
    return _assemble([
        ('h', 0xB510), ('ldr', 4, ENEMY_PARTY), ('h', 0x0020, 0x8C21),
        ('ldr', 3, GBA_BASE + art.SEED + 4), ('h', 0x681B, 0x3B01, 0x3300 | SELECTOR, 0x681B),
        ('bl', 'call'), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'normal'), ('h', 0x68C1), ('b', 14, 'done'),
        ('label', 'normal'), ('h', 0x6881), ('label', 'done'), ('h', 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _portrait(read):
    # Replace the allocated sprite's source frames before the native OAM copy.
    return _assemble([
        ('h', 0x0004, 0x0624, 0x0E24, 0xB460, 0x2C3F), ('b', 8, 'resume'),
        *_call(read), ('h', 0x2800), ('b', 0, 'resume'), ('h', 0x000E, 0x6800),
        ('h', 0x0121, 0x1909, 0x0089), ('ldr', 2, SPRITES), ('h', 0x188D, 0x2800), ('b', 0, 'palette'),
        ('h', 0x68E9, 0x6809, 0x2201),
        ('ldr', 3, GBA_BASE + art.SEED + 4), ('h', 0x681B, 0x3B01, 0x3300 | DECOMPRESS, 0x681B, 0x3301),
        ('bl', 'call'),
        ('label', 'palette'), ('h', 0x0030, 0x7969, 0x0909, 0x3110, 0x0109, 0x2220), *_call(LOAD_PALETTE),
        ('label', 'resume'), ('h', 0xBC60), ('ldr', 0, SPRITES), *_jump(GBA_BASE + PORTRAIT + 8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _exit(read):
    # Keep the form's palette while the native capture sprite slides away.
    return _assemble([
        ('h', 0x0924, 0xB407), *_call(read), ('h', 0x2800), ('b', 0, 'normal'),
        ('h', 0x0008, 0xB003), ('b', 14, 'resume'),
        ('label', 'normal'), ('h', 0xBC07), *_call(GET_PALETTE),
        ('label', 'resume'), ('h', 0x0124), *_jump(GBA_BASE + EXIT + 8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items())
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES)):
        raise RomError('Pokédex form portraits need the verified native capture page')
    address = art._owner(rom)
    seed = art._seed(art.selector(rom, address))
    if (struct.unpack_from('<I', seed, SELECTOR)[0] != art.selector(rom, address) | 1
            or DECOMPRESS >= 256 or SELECTOR >= 256):
        raise RomError('Pokédex form portraits need the verified shared artwork directory')


def _programs(read):
    return {PORTRAIT: _portrait(read) + MAGIC + struct.pack('<I', read), EXIT: _exit(read)}


def _owner(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return False
    _native(rom)
    at = rom.pointer(PORTRAIT + 4) - 1
    directory = at + len(_portrait(0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Pokédex form portrait directory differs')
    read = struct.unpack('<I', rom.read(directory + len(MAGIC), 4))[0]
    for offset, payload in ((read - GBA_BASE, _read_form()), *(
            (rom.pointer(site + 4) - 1, code) for site, code in _programs(read).items())):
        if (offset & 3 or (offset, offset + len(payload)) not in rom.allocations
                or rom.read(offset, len(payload)) != payload):
            raise RomError('Pokédex form portrait runtime differs')
    for site in BEFORE:
        if rom.read(site, 8) != hook(rom.pointer(site + 4) - 1):
            raise RomError('Pokédex form portrait capture hook differs')
    return True


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items()):
        raise RomError('Pokédex form portraits require the original capture-page hooks')
    for site, raw in BEFORE.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Pokédex captured form portraits')


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _native(rom)
    if _owner(rom):
        raise RomError('Pokédex capture portraits already read the caught form')
    reader = _read_form()
    with rom.transaction('Show the captured form on the native Pokédex entry page'):
        read = _allocate_best(rom, len(reader), 0, len(rom.data))
        rom.write(read, reader)
        programs = _programs(GBA_BASE + read)
        for site, code in programs.items():
            offset = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(offset, code)
            rom.write(site, hook(offset))
        _owner(rom)
    return {'runtime_bytes': len(reader) + sum(map(len, programs.values())), 'picture_bytes': 0, 'audio_bytes': 0}
