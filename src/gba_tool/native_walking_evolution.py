"""Count completed on-foot field steps for the first conscious party member."""

import hashlib
from pathlib import Path
import struct

from . import native_primeape_evolution as primeape, walking_evolution_adaptation as legacy
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


SPECIES = {species: target for species, _, target, _ in legacy.ROWS}
METHOD, REQUIRED_STEPS, TAG = 1, 1000, 0xC800
STORAGE, PARTY = primeape.STORAGE, primeape.PARTY
PROGRESS = TAG + REQUIRED_STEPS
AVATAR = 0x02037590
STEP, DISPATCH = 0x9C07C, 0x1F081C8
STEP_BEFORE = bytes.fromhex('e8f7a2fb9ff080f8')
CHECK_NORMAL, CHECK_PASS, CHECK_FAIL = 0x09F056D8, 0x09F055F6, 0x09F05628
DISPATCH_BEFORE = struct.pack('<I', CHECK_NORMAL)
STEP_STAT, STEP_MAP_TIMER = 0x080847C4, 0x0813B184
METHOD_HEADER = struct.pack('<BBH', METHOD, 0, REQUIRED_STEPS)
TARGETS = b''.join(struct.pack('<HH', species, target) for species, target in SPECIES.items()) + b'\0\0'
PARTS = ('lead', 'target', 'step', 'evolution')
MAGIC = b'WALKE01\0'
DIRECTORY = struct.Struct('<4I')
SOURCE = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/data/pokemon/species_info/gen_9_families.h'
SOURCE_SHA256 = '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'
DEPENDENCIES = (
    (0x9C070, STEP), (STEP + 8, 0x9C096),       # Committed native field step.
    (0x8BC38, 0x8BC58),                        # Original avatar pointer.
    (0x847C4, 0x847FC), (0x13B184, 0x13B1CE),  # Displaced native calls.
    (0x1F055B6, 0x1F05640), (0x1F056CA, 0x1F056E6),
)


def lead_code():
    # Return the first present, conscious, non-egg record in the six party slots.
    return _assemble([
        ('ldr', 0, PARTY), ('ldr', 1, PARTY + 600),
        ('label', 'loop'), ('h', 0x7CC2, 0x2307, 0x401A, 0x2A02), ('b', 1, 'next'),
        ('h', 0x8C02, 0x2A00), ('b', 0, 'next'),
        ('h', 0x0003, 0x3356, 0x881A, 0x2A00), ('b', 1, 'done'),
        ('label', 'next'), ('h', 0x3064, 0x4288), ('b', 3, 'loop'),
        ('h', 0x2000), ('label', 'done'), ('h', 0x4770),
    ])


def target_code(table):
    # r0 species -> its exact native evolution target, or zero.
    return _assemble([
        ('ldr', 1, table), ('label', 'loop'), ('h', 0x880A, 0x2A00), ('b', 0, 'none'),
        ('h', 0x4290), ('b', 0, 'found'), ('h', 0x3104), ('b', 14, 'loop'),
        ('label', 'found'), ('h', 0x8848, 0x4770), ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def step_code(leader, target):
    load = 0x8821 | (STORAGE // 2) << 6
    store = 0x8021 | (STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB410), *_call(STEP_STAT),
        ('ldr', 0, AVATAR), ('h', 0x7800, 0x2101, 0x4208), ('b', 0, 'continue'),
        *_call(leader), ('h', 0x2800), ('b', 0, 'continue'),
        ('h', 0x0004, 0x8C20), *_call(target), ('h', 0x2800), ('b', 0, 'continue'),
        ('h', load, 0x2900), ('ldr', 2, TAG), ('b', 0, 'new'),
        ('h', 0x4291), ('b', 9, 'continue'), ('ldr', 3, PROGRESS), ('h', 0x4299), ('b', 2, 'continue'),
        ('b', 14, 'add'), ('label', 'new'), ('h', 0x0011),
        ('label', 'add'), ('h', 0x3101, store),
        ('label', 'continue'), ('h', 0xBC10), *_call(STEP_MAP_TIMER),
        *_jump(GBA_BASE + STEP + 8), ('label', 'call'), ('h', 0x4718),
    ])


def evolution_code(leader, target):
    # r5 is the original row, ip is species, sl holds the party mon, fp the mode.
    load = 0x8800 | (STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB40F, 0x4660), *_call(target), ('h', 0x2800), ('b', 0, 'stock'),
        ('h', 0x88AA, 0x4290), ('b', 1, 'stock'),
        ('h', 0x682A), ('ldr', 1, int.from_bytes(METHOD_HEADER, 'little')), ('h', 0x428A), ('b', 1, 'stock'),
        ('h', 0x88EA, 0x2A00), ('b', 1, 'failed'),
        ('h', 0x4658, 0x2800), ('b', 1, 'failed'), *_call(leader),
        ('h', 0x4652, 0x4290), ('b', 1, 'failed'),
        ('h', load), ('ldr', 1, PROGRESS), ('h', 0x4288), ('b', 1, 'failed'),
        ('h', 0xBC0F), *_jump(CHECK_PASS),
        ('label', 'failed'), ('h', 0xBC0F), *_jump(CHECK_FAIL),
        ('label', 'stock'), ('h', 0xBC0F), *_jump(CHECK_NORMAL),
        ('label', 'call'), ('h', 0x4718),
    ])


def programs(at):
    return {
        'lead': lead_code(),
        'target': target_code(at['target'] + len(target_code(0))) + TARGETS,
        'step': step_code(at['lead'], at['target']) + MAGIC + DIRECTORY.pack(*(at[key] for key in PARTS)),
        'evolution': evolution_code(at['lead'], at['target']),
    }


def _step_hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', target + 1)


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[STEP:STEP + 8] != STEP_BEFORE
            or rom.source[DISPATCH:DISPATCH + 4] != DISPATCH_BEFORE):
        raise RomError('Walking evolutions require the verified native step and evolution dispatch')


def _dependencies(rom):
    _native(rom)
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Walking evolution native dependency differs at {start:#x}')
    # The same persistent BoxPokemon field is already audited for Primeape.
    primeape._dependencies(rom)


def _check_rows(rom, steps):
    table = rom.pointer(0x6D140)
    for species, target in SPECIES.items():
        row = struct.pack('<BBHHH', METHOD, 0, steps, target, 0) + bytes(32)
        if rom.read(table + species * 40, 40) != row:
            raise RomError(f'Walking evolution row for {species} differs')


def _owner(rom):
    start = rom.pointer(STEP + 4) - 1
    directory = start + len(step_code(0, 0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Walking evolution runtime directory differs')
    addresses = dict(zip(PARTS, DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))))
    if addresses['step'] != GBA_BASE + start or len(set(addresses.values())) != len(PARTS):
        raise RomError('Walking evolution runtime addresses differ')
    for key, data in programs(addresses).items():
        offset = addresses[key] - GBA_BASE
        if offset & 3 or (offset, offset + len(data)) not in rom.allocations or rom.read(offset, len(data)) != data:
            raise RomError(f'Walking evolution complete {key} owner differs')
    if (rom.read(STEP, 8) != _step_hook(addresses['step'])
            or rom.read(DISPATCH, 4) != struct.pack('<I', addresses['evolution'])):
        raise RomError('Walking evolution native hook differs')
    _dependencies(rom)
    _check_rows(rom, REQUIRED_STEPS)
    return addresses


def authorize(rom):
    _native(rom)
    for site, size in ((STEP, 8), (DISPATCH, 4)):
        if not rom._writable(site, site + size):
            rom.authorize(site, site + size, 'Walking evolution native steps')


def approved_references(rom):
    try:
        addresses = _owner(rom)
        return {STEP + 4: addresses['step'] + 1, DISPATCH: addresses['evolution']}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    try:
        if rom.read(STEP, 8) != STEP_BEFORE or rom.read(DISPATCH, 4) != DISPATCH_BEFORE:
            _owner(rom)
        elif project.adapter.species_count > max(SPECIES):
            table = rom.pointer(0x6D140)
            for species in SPECIES:
                if rom.read(table + species * 40, 4) == METHOD_HEADER:
                    raise RomError('Walking evolution row exists without its native step counter')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Walking evolution: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if rom.read(STEP, 8) != STEP_BEFORE or rom.read(DISPATCH, 4) != DISPATCH_BEFORE:
        raise RomError('Walking evolutions require the original dispatch entries')
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise RomError('Pinned walking evolution data differs')
    _check_rows(rom, 0)
    sizes = {key: len(data) for key, data in programs(dict.fromkeys(PARTS, 0)).items()}
    with rom.transaction('Count individual on-foot steps for three walking evolutions'):
        addresses = {key: GBA_BASE + _allocate_best(rom, sizes[key], 0, len(rom.data))
                     for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, data in programs(addresses).items():
            rom.write(addresses[key] - GBA_BASE, data)
        rom.write(STEP, _step_hook(addresses['step']))
        rom.write_pointer(DISPATCH, addresses['evolution'] - GBA_BASE)
        for species, target in SPECIES.items():
            row = {'method': METHOD, 'qualifier': 0, 'parameter': REQUIRED_STEPS, 'target': target, 'auxiliary': 0}
            project.adapter.update_record('evolutions', species, {'evolutions': [row]})
        _owner(rom)
    return {'species': list(SPECIES), 'required_steps': REQUIRED_STEPS, 'bytes': sum(sizes.values()), 'extra_ram': 0}
