"""Use Bloodmoon Ursaluna's effort yield when its saved form faints."""

from hashlib import sha256
import struct

from . import gen9_assets, native_bloodmoon_ursaluna as form
from .dragonize import _allocate_best
from .native_primeape_evolution import BATTLE_MONS, PARTY_INDEXES, POSITIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, hook


SITE, ENTRY, CALLER = 0x1D5A8AC, 0x1D5A850, 0x1D5AC1E
BEFORE = bytes.fromhex('1b68009300230293')
FAINTED, ENEMY, BASE_STATS_POINTER = 0x0202420D, 0x02024744, 0x080001BC
SP_ATTACK_YIELD = bytes(10) + struct.pack('<H', 3 << 8) + bytes(16)


def _code(tag, row):
    # r6 is the defeated species. Substitute the source for the native EV loop.
    return _assemble([
        ('h', 0xB507), ('ldr', 0, form.SPECIES), ('h', 0x4286), ('b', 1, 'stock'),
        ('ldr', 0, FAINTED), ('h', 0x7800, 0x2803), ('b', 8, 'stock'),
        ('ldr', 1, POSITIONS), ('h', 0x5C09, 0x2903), ('b', 8, 'stock'),
        ('h', 0x2201, 0x4211), ('b', 0, 'stock'),
        ('h', 0x2158, 0x0002, 0x434A), ('ldr', 1, BATTLE_MONS), ('h', 0x1852, 0x8D11, 0x2900),
        ('b', 1, 'stock'), ('ldr', 1, PARTY_INDEXES), ('h', 0x0042, 0x5A88, 0x2805), ('b', 8, 'stock'),
        ('h', 0x2164, 0x4348), ('ldr', 1, ENEMY), ('h', 0x1840), *_call(tag),
        ('h', 0x2800), ('b', 0, 'stock'), ('ldr', 3, (row - 28 * form.SPECIES) & 0xFFFFFFFF),
        ('b', 14, 'store'), ('label', 'stock'), ('ldr', 3, BASE_STATS_POINTER), ('h', 0x681B),
        ('label', 'store'), ('h', 0x9304, 0xBC07, 0xBC08, 0x469E, 0x2300, 0x9302),
        ('ldr', 3, GBA_BASE + SITE + 9), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def _program(tag, start):
    return _code(tag, start + len(_code(tag, 0))) + SP_ATTACK_YIELD


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + len(BEFORE)] != BEFORE:
        raise RomError('Bloodmoon effort yield requires the reviewed native battle code')
    if not rom._writable(SITE, SITE + len(BEFORE)):
        rom.authorize(SITE, SITE + len(BEFORE), 'Read Bloodmoon Ursaluna’s effort yield from its saved form')


def _dependencies(rom):
    for start, end in ((ENTRY, SITE), (SITE + len(BEFORE), 0x1D5A9AC), (CALLER - 10, CALLER + 4)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Bloodmoon effort yield native route differs at {start:#x}')
    at = rom.pointer(BASE_STATS_POINTER - GBA_BASE) + 28 * form.SPECIES
    if rom.read(at + 10, 2) != b'\x0c\x00':
        raise RomError('Ordinary Ursaluna does not have the reviewed Attack effort yield')
    tag = form.routes(rom).get('tag')
    if not tag:
        raise RomError('Bloodmoon effort yield requires the saved form')
    return tag


def owner(rom):
    if rom.read(SITE, len(BEFORE)) == BEFORE:
        return None
    tag = _dependencies(rom)
    start = rom.pointer(SITE + 4) - 1
    program = _program(tag, GBA_BASE + start)
    if (start % 4 or (start, start + len(program)) not in rom.allocations
            or rom.read(start, len(program)) != program or rom.read(SITE, 8) != hook(start)):
        raise RomError('Bloodmoon effort yield program differs')
    return start


def validate(project):
    try:
        owner(project.rom)
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    source = (gen9_assets.SOURCE_ROOT / form.SOURCE).read_bytes()
    bloodmoon = b'[SPECIES_URSALUNA_BLOODMOON] ='
    if (sha256(source).hexdigest() != form.SOURCE_SHA
            or b'.evYield_SpAttack = 3,' not in source.split(bloodmoon, 1)[1].split(b'.bodyColor', 1)[0]):
        raise RomError('The pinned Bloodmoon effort yield differs')
    authorize(rom)
    tag = _dependencies(rom)
    if owner(rom) is not None:
        raise RomError('Bloodmoon effort yield is already installed')
    size = len(_program(tag, GBA_BASE))
    with rom.transaction('Award Special Attack effort for defeating Bloodmoon Ursaluna'):
        start = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(start, _program(tag, GBA_BASE + start))
        rom.write(SITE, hook(start))
        if owner(rom) != start:
            raise RomError('Bloodmoon effort yield hook did not resolve')
    return {'hook': SITE, 'owner': start, 'runtime_bytes': size, 'effort': {'special_attack': 3}}
