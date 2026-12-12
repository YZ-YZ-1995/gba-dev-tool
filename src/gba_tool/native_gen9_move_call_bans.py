"""Enforce pinned Gen 9 protections in three native move-call commands."""

import hashlib
from pathlib import Path
import struct

from . import gen9
from .dragonize import _allocate_best
from .native_move_traits import MEMBERSHIP_HELPER
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


TORQUES = (983, 984, 985, 986, 987)
RULES = {
    'mirror': (939, 943, 950, 954, 955, 967, 968, 969, 970, *TORQUES, 995),
    'copycat': (*TORQUES, 995),
    'me_first': (981, *TORQUES),
}
SOURCE_FLAGS = {'mirror': 'mirrorMoveBanned', 'copycat': 'copycatBanned', 'me_first': 'meFirstBanned'}
SOURCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
SOURCE_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'

SITES = (0x1D53CEC, 0x1D6441C, 0x1D64870)
BEFORE = tuple(bytes.fromhex(value) for value in ('0f4a104b11680b40', 'faf710fe124c0028', 'faf7e6fb002818d1'))
CURSOR, HIT_MARKER, ATTACK_STRING = 0x02024214, 0x02024280, 0xFFFFFBFF
FAIL = (0x09D53D02, 0x09D6444E, 0x09D648AA)
RESUME = (0x09D53CF4, 0x09D64424, 0x09D64878)
PARTS = tuple(RULES)
MAGIC = b'G9CALL1\0'
DIRECTORY = struct.Struct('<3I')
DEPENDENCIES = (
    (0x1D53CCC, SITES[0]), (SITES[0] + 8, 0x1D53D3C),
    (0x1D64410, SITES[1]), (SITES[1] + 8, 0x1D6447C),
    (0x1D64840, SITES[2]), (SITES[2] + 8, 0x1D648C8), (0x1D648CC, 0x1D648D4),
    (MEMBERSHIP_HELPER, MEMBERSHIP_HELPER + 20),
)


def entry(index, table):
    # The native command already holds the candidate in r0. Keep r1, which is
    # either the old blacklist or the battler address needed by native failure.
    code = [('h', 0xB403), ('ldr', 1, table), *_call(GBA_BASE + MEMBERSHIP_HELPER),
            ('h', 0x2800, 0xBC03), ('b', 1, 'banned')]
    if index == 0:
        code += [('ldr', 2, HIT_MARKER), ('ldr', 3, ATTACK_STRING), ('h', 0x6811, 0x400B)]
    else:
        code += [*_call(GBA_BASE + MEMBERSHIP_HELPER), ('h', 0x2800)]
        if index == 1:
            code += [('ldr', 4, CURSOR)]
        else:
            code += [('b', 1, 'banned')]
    code += [*_jump(RESUME[index]), ('label', 'banned')]
    if index == 1:
        code += [('ldr', 4, CURSOR)]
    return _assemble(code + [*_jump(FAIL[index]), ('label', 'call'), ('h', 0x4718)])


def programs(addresses):
    result = {}
    for index, key in enumerate(PARTS):
        listing = struct.pack(f'<{len(RULES[key]) + 1}H', *RULES[key], 0xFFFF)
        result[key] = entry(index, addresses[key] + len(entry(index, 0))) + listing
    result['mirror'] += MAGIC + DIRECTORY.pack(*(addresses[key] for key in PARTS))
    return result


def _hook(address):
    return bytes.fromhex('004b1847') + struct.pack('<I', address + 1)


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[site:site + 8] for site in SITES) != BEFORE):
        raise RomError('Gen 9 move calls require the verified native commands')


def _dependencies(rom):
    _native(rom)
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Gen 9 move-call native dependency differs at {start:#x}')
    if rom.pointer(0x1D648C8) != rom.pointer(0x4E9F0):
        raise RomError('Me First differs from the native battle move table')


def _references(project):
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise RomError('Pinned Gen 9 move-call rules differ')
    expected = {key: [] for key in PARTS}
    for move, row in enumerate(gen9.load_pack()['moves'], 938):
        if row['key'] in ('tera_blast', 'tera_starstorm'):
            continue
        start = data.find(f"[{row['source_symbol']}]".encode('ascii'))
        if start < 0:
            continue
        end = data.find(b'[MOVE_', start + 2)
        definition = data[start:end]
        for key, flag in SOURCE_FLAGS.items():
            if f'.{flag} = TRUE,'.encode('ascii') in definition:
                expected[key].append(move)
    if {key: tuple(moves) for key, moves in expected.items()} != RULES:
        raise RomError('Fixed move-call membership differs')
    rows = gen9.load_pack()['moves']
    for move in sorted(set().union(*RULES.values())):
        if project.adapter.get_record('moves', move)['name'] != rows[move - 938]['name']:
            raise RomError(f'Gen 9 move-call move identity differs at {move}')


def _owner(rom):
    _dependencies(rom)
    start = rom.pointer(SITES[0] + 4) - 1
    directory = start + len(entry(0, 0)) + 2 * (len(RULES['mirror']) + 1)
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Gen 9 move-call runtime directory differs')
    addresses = dict(zip(PARTS, DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))))
    if addresses['mirror'] != start + GBA_BASE or len(set(addresses.values())) != len(PARTS):
        raise RomError('Gen 9 move-call runtime addresses differ')
    for site, (key, data) in zip(SITES, programs(addresses).items()):
        offset = addresses[key] - GBA_BASE
        if (offset & 3 or (offset, offset + len(data)) not in rom.allocations
                or rom.read(offset, len(data)) != data or rom.read(site, 8) != _hook(addresses[key])):
            raise RomError(f'Gen 9 {key} complete owner differs')
    return addresses


def authorize(rom):
    _native(rom)
    for site in SITES:
        if not rom._writable(site, site + 8):
            rom.authorize(site, site + 8, 'Gen 9 native move-call restrictions')


def approved_references(rom):
    try:
        addresses = _owner(rom)
        return {site + 4: addresses[key] + 1 for site, key in zip(SITES, PARTS)}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    try:
        if tuple(rom.read(site, 8) for site in SITES) != BEFORE:
            _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Gen 9 move-call restrictions: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    _references(project)
    if tuple(rom.read(site, 8) for site in SITES) != BEFORE:
        raise RomError('Gen 9 move-call restrictions require the untouched command hooks')
    sizes = {key: len(data) for key, data in programs(dict.fromkeys(PARTS, 0)).items()}
    with rom.transaction('Apply native Mirror Move, Copycat and Me First restrictions'):
        addresses = {key: GBA_BASE + _allocate_best(rom, sizes[key], 0, len(rom.data))
                     for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for site, (key, data) in zip(SITES, programs(addresses).items()):
            rom.write(addresses[key] - GBA_BASE, data)
            rom.write(site, _hook(addresses[key]))
        _owner(rom)
    return {'moves': {key: list(moves) for key, moves in RULES.items()}, 'bytes': sum(sizes.values()), 'extra_ram': 0}
