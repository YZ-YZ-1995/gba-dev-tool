"""Append Paldea's three first partners to the existing Route 101 bag."""

import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


STARTERS = (1200, 1203, 1206)
PALDEA_GROUP = 8
LEFT_RIGHT_BOUND, RESOLVER_CELL = 0x14A385C, 0x133EE0
BASE_BOUND, NEW_BOUND = b'\x06\x2b', b'\x07\x2b'
NATIVE_RESOLVER, SPECIES_VAR = 0x094A42F5, 0x020375E6
BASE_RESOLVER = struct.pack('<I', NATIVE_RESOLVER)
READERS = ((0x133EDC, RESOLVER_CELL), (0x1342A0, 0x1342A6), (0x1343A2, 0x1343A8),
           (0x134426, 0x134436), (0x14A3850, LEFT_RIGHT_BOUND),
           (LEFT_RIGHT_BOUND + 2, 0x14A3894), (NATIVE_RESOLVER - GBA_BASE - 1, 0x14A4320),
           (0x14A33E2, 0x14A3400), (0x1EC40B, 0x1EC43E), (0x1EC463, 0x1EC495))


def _resolver():
    # The original task holds the region at +0x20 and the bag slot at +8.
    return _assemble([
        ('h', 0x8C03, 0x2B00 | PALDEA_GROUP), ('b', 1, 'stock'),
        ('h', 0x8901, 0x2902), ('b', 9, 'selected'), ('h', 0x2100),
        ('label', 'selected'), ('h', 0x004A, 0x1889), ('ldr', 0, STARTERS[0]), ('h', 0x1840),
        ('ldr', 1, SPECIES_VAR), ('h', 0x8008, 0x4770),
        ('label', 'stock'), ('ldr', 3, NATIVE_RESOLVER), ('h', 0x4718),
    ])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[LEFT_RIGHT_BOUND:LEFT_RIGHT_BOUND + 2] != BASE_BOUND
            or rom.source[RESOLVER_CELL:RESOLVER_CELL + 4] != BASE_RESOLVER):
        raise RomError('Paldea starters require the verified original Route 101 bag')
    for at, size in ((LEFT_RIGHT_BOUND, 2), (RESOLVER_CELL, 4)):
        if not rom._writable(at, at + size):
            rom.authorize(at, at + size, 'Extend the original first-partner selection')


def _check(project):
    rom = project.rom
    if any(rom.read(a, b - a) != rom.source[a:b] for a, b in READERS):
        raise RomError('The native bag, confirmation, or rival readers differ')
    national = rom.pointer(0x6D448)
    for species, dex, name in zip(STARTERS, (906, 909, 912), ('新叶喵', '呆火鳄', '润水鸭'), strict=True):
        record = project.adapter.get_record('species', species)
        if (record['name'].strip() != name
                or rom.read(national + 2 * (species - 1), 2) != struct.pack('<H', dex)):
            raise RomError(f'Paldea first-partner identity differs for {species}')


def owner(project):
    rom = project.rom
    bound, cell = rom.read(LEFT_RIGHT_BOUND, 2), rom.read(RESOLVER_CELL, 4)
    if (bound, cell) == (BASE_BOUND, BASE_RESOLVER):
        return None
    _check(project)
    at = rom.pointer(RESOLVER_CELL) - 1
    code = _resolver()
    if (bound != NEW_BOUND or at < 0 or at % 4 or (at, at + len(code)) not in rom.allocations
            or rom.read(at, len(code)) != code):
        raise RomError('Paldea first-partner selection runtime differs')
    return at


def validate(project):
    try:
        owner(project)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _check(project)
    if owner(project) is not None:
        raise RomError('Paldea first partners are already installed')
    code = _resolver()
    with rom.transaction('Add the Paldea trio after the original eight starter groups'):
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        rom.write(LEFT_RIGHT_BOUND, NEW_BOUND)
        rom.write_pointer(RESOLVER_CELL, at + 1)
        if owner(project) != at:
            raise RomError('Paldea starter selector did not resolve')
    return {'species': STARTERS, 'group': PALDEA_GROUP, 'runtime_bytes': len(code), 'owner': at}
