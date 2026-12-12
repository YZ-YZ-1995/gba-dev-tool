"""Persist Tatsugiri's wild pose in the native Pokemon and BoxPokemon records."""

from hashlib import sha256
import struct

from .dragonize import _allocate_best
from .native_primeape_evolution import STORAGE
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, hook


SPECIES, DEX, TAG = 1272, 978, 0x71C0
POSES = ('curly', 'droopy', 'stretchy')
SOURCE_HASH = '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'
WILD_SLOT, WILD_CELL = 10, 0x9F425A
MAGIC = b'TATPOSE1'
DIRECTORY = struct.Struct('<8sI')


def tag_code():
    # r0 is a Pokemon or BoxPokemon. The entire tag is checked independently of PID.
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'base'),
        ('h', 0x8800 | (STORAGE // 2 << 6)), ('ldr', 1, TAG + 1),
        ('h', 0x1A40, 0x2801), ('b', 8, 'base'), ('h', 0x3001, 0x4770),
        ('label', 'base'), ('h', 0x2000, 0x4770),
    ])


def wild_code():
    # Divide the existing PID's upper halfword into three nearly equal ranges.
    # A second RNG draw would alter the following wild-generation behavior.
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'done'),
        ('h', 0x8801 | (STORAGE // 2 << 6), 0x2900), ('b', 1, 'done'),
        ('h', 0x6801, 0x0C09), ('ldr', 2, 0x5555), ('h', 0x4291), ('b', 3, 'done'),
        ('ldr', 2, 0xAAAB), ('h', 0x4291), ('ldr', 1, TAG + 1), ('b', 3, 'store'),
        ('h', 0x3101), ('label', 'store'), ('h', 0x8001 | (STORAGE // 2 << 6)),
        ('label', 'done'), ('h', 0x4770),
    ])


def _recognize(rom, tag):
    national = rom.pointer(0x6D448)
    if rom.read(national + 2 * (SPECIES - 1), 2) != struct.pack('<H', DEX):
        raise RomError('Tatsugiri species identity differs')
    start = tag - GBA_BASE
    lookup = tag_code()
    program = lookup + wild_code()
    if (start & 3 or (start, start + len(program)) not in rom.allocations
            or rom.read(start, len(program)) != program):
        raise RomError('The Tatsugiri pose program differs')
    return {'tag': tag, 'wild': tag + len(lookup)}


def routes(rom):
    from . import native_squawkabilly_plumage as shared

    if rom.read(shared.WILD_RETURN, 8) == shared.BEFORE[shared.WILD_RETURN]:
        return {}
    return shared._wild_owner(rom, shared._tauros(rom)[0])[1]


def install(project):
    from . import native_squawkabilly_plumage as shared
    from .gen9_assets import SOURCE_ROOT

    source = SOURCE_ROOT / 'src/data/pokemon/species_info/gen_9_families.h'
    if sha256(source.read_bytes()).hexdigest() != SOURCE_HASH:
        raise RomError('Pinned Tatsugiri form source differs')
    rom = project.rom
    installed = shared.owner(rom)
    if not installed or routes(rom):
        raise RomError('Tatsugiri requires the verified shared wild generator without a pose route')
    base = WILD_CELL - WILD_SLOT * 4 - 2
    table = project.wild_encounters._tables.get(base)
    if (table is None or table['maps'] != [shared.HABITAT]
            or rom.read(WILD_CELL - 2, 4) != struct.pack('<BBH', 50, 50, SPECIES)):
        raise RomError('The native Tatsugiri encounter differs')
    tauros, _ = shared._tauros(rom)
    old = installed[shared.WILD_RETURN]
    program = tag_code() + wild_code()
    with rom.transaction('Record wild Tatsugiri poses in native saved Pokémon'):
        rom.release(old, old + len(shared._stamp(tauros)))
        start = _allocate_best(rom, len(program), 0, len(rom.data))
        rom.write(start, program)
        addresses = _recognize(rom, start + GBA_BASE)
        code = shared._stamp(tauros, addresses['wild']) + DIRECTORY.pack(MAGIC, addresses['tag'])
        entry = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(entry, code)
        rom.write(shared.WILD_RETURN, hook(entry))
        shared.owner(rom)
    return {'poses': POSES, 'wild_map': shared.HABITAT, **addresses}
