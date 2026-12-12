"""Extend the existing Sleep Talk, Assist and Instruct move filters."""

import hashlib
import struct

from . import gen9, native_gen9_move_call_bans as earlier
from .dragonize import _allocate_best
from .native_move_traits import MEMBERSHIP_HELPER
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


SLEEP_TALK, ASSIST, INSTRUCT = 214, 274, 652
ELECTRO_SHOT, BURNING_BULWARK = 992, 995
TORQUES = earlier.TORQUES
RULES = {SLEEP_TALK: (*TORQUES, ELECTRO_SHOT), ASSIST: (*TORQUES, BURNING_BULWARK),
         INSTRUCT: (*TORQUES, ELECTRO_SHOT)}
FLAGS = {SLEEP_TALK: 'sleepTalkBanned', ASSIST: 'assistBanned', INSTRUCT: 'instructBanned'}
CURRENT_MOVE = 0x020241EA
PICKER, CHECK, SLEEP_MASK = 0x1D57FB0, 0x1D6437C, 0x1D580E0
SHARED_TABLE, INSTRUCT_TABLE = 0x1D58094, 0x1D643F0
HOOKS = (PICKER, CHECK, SLEEP_MASK)
BEFORE = tuple(bytes.fromhex(value) for value in ('0c224243374bd25c', 'faf760fe0028dfd1', 'ff2229003000f6f727fe'))
DEPENDENCIES = (
    (PICKER + 8, SHARED_TABLE), (SHARED_TABLE + 4, 0x1D580A8),
    (0x1D580A8, SLEEP_MASK), (SLEEP_MASK + 10, 0x1D58174), (0x1D58174, 0x1D58220),
    (0x1D6432C, CHECK), (CHECK + 8, INSTRUCT_TABLE), (INSTRUCT_TABLE + 4, 0x1D64410),
    (0x1D773C4, 0x1D773C8), (0x1D77498, 0x1D7749C), (0x1D7A0E0, 0x1D7A0E4),
    (MEMBERSHIP_HELPER, MEMBERSHIP_HELPER + 20),
    (0x1D4ED38, 0x1D4ED4A), (0x1D4EF22, 0x1D4EF3A),
)


def picker_code(table):
    # r0 is the candidate move. Both random selectors share the same missing
    # restrictions. The original predicate already refuses their other entries.
    return _assemble([
        ('h', 0xB503), ('ldr', 3, CURRENT_MOVE), ('h', 0x881B, 0x2BD6), ('b', 0, 'check'),
        ('ldr', 1, ASSIST), ('h', 0x428B), ('b', 1, 'stock'), ('label', 'check'),
        ('ldr', 1, table), *_call(GBA_BASE + MEMBERSHIP_HELPER), ('h', 0x2800), ('b', 1, 'deny'),
        ('label', 'stock'), ('h', 0xBC03, 0xBC08, 0x469E, 0x220C, 0x4342),
        ('ldr', 3, GBA_BASE + SHARED_TABLE), ('h', 0x681B, 0x5CD2),
        ('ldr', 3, GBA_BASE + PICKER + 9), ('h', 0x4718),
        ('label', 'deny'), ('h', 0xBC03, 0x2000, 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def instruct_code(table):
    # Preserve the original candidate and list for its first native check.
    return _assemble([
        ('h', 0xB403), ('ldr', 1, table), *_call(GBA_BASE + MEMBERSHIP_HELPER),
        ('h', 0x2800, 0xBC03), ('b', 1, 'deny'),
        *_call(GBA_BASE + MEMBERSHIP_HELPER), ('h', 0x2800), ('b', 1, 'deny'),
        *_jump(GBA_BASE + CHECK + 8), ('label', 'deny'), *_jump(0x09D64344),
        ('label', 'call'), ('h', 0x4718),
    ])


def sleep_mask_code():
    # r5 contains eligible slots. CheckMoveLimitations builds a disallowed
    # mask from its second argument, so start it at zero and subtract its bits.
    # The native random selector already fails when the result is empty.
    return _assemble([
        ('h', 0x0030, 0x2100, 0x22FF), *_call(0x09D4ED38),
        ('h', 0x0029, 0x4381, 0x0008), *_jump(GBA_BASE + SLEEP_MASK + 10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _body(program, address, moves):
    if moves is None:
        return program()
    return program(address + len(program(0))) + struct.pack(f'<{len(moves) + 1}H', *moves, 0xFFFF)


def _hook(address, size):
    return bytes.fromhex('004b1847') + struct.pack('<I', address + 1) + b'\xc0\x46' * ((size - 8) // 2)


def _source(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[site:site + len(raw)] for site, raw in zip(HOOKS, BEFORE)) != BEFORE):
        raise RomError('Gen 9 repeat calls require the verified native commands')


def _dependencies(rom):
    _source(rom)
    for start, end in DEPENDENCIES:
        current = rom.read(start, end - start)
        if current != rom.source[start:end] and start == 0x1D4EF22:
            from . import champions_first_turn
            champions_first_turn.owner(rom)
            offset = champions_first_turn.MASK - start
            original = champions_first_turn.HOOKS[champions_first_turn.MASK]
            current = current[:offset] + original + current[offset + len(original):]
        if current != rom.source[start:end]:
            raise RomError(f'Gen 9 repeat call dependency differs at {start:#x}')
    table = rom.pointer(0x4E9F0)
    if any(rom.pointer(site) != table for site in (SHARED_TABLE, INSTRUCT_TABLE)):
        raise RomError('Gen 9 repeat calls disagree with the native move table')
    if (rom.read(table + ELECTRO_SHOT * 12, 1) != b'\x47'
            or rom.read(table + BURNING_BULWARK * 12, 1) != b'\x22'):
        raise RomError('Native exclusions for Electro Shot or Burning Bulwark differ')


def _verify_rules(project):
    source = earlier.SOURCE.read_bytes()
    if hashlib.sha256(source).hexdigest() != earlier.SOURCE_SHA256:
        raise RomError('Pinned Gen 9 repeat-call rules differ')
    actual = {move: [] for move in RULES}
    catalog = gen9.load_pack()['moves']
    for move, row in enumerate(catalog, 938):
        if row['key'] in ('tera_blast', 'tera_starstorm'):
            continue
        start = source.find(f"[{row['source_symbol']}]".encode('ascii'))
        if start < 0:
            continue
        end = source.find(b'[MOVE_', start + 2)
        for caller, flag in FLAGS.items():
            if f'.{flag} = TRUE,'.encode('ascii') in source[start:end]:
                actual[caller].append(move)
    if {move: tuple(banned) for move, banned in actual.items()} != RULES:
        raise RomError('Fixed Gen 9 repeat-call membership differs')
    for move in sorted(set().union(*RULES.values())):
        if project.adapter.get_record('moves', move)['name'] != catalog[move - 938]['name']:
            raise RomError(f'Gen 9 repeat-call move identity differs at {move}')
    for move, name in ((SLEEP_TALK, '梦话'), (ASSIST, '借助'), (INSTRUCT, '号令')):
        if project.adapter.get_record('moves', move)['name'] != name:
            raise RomError(f'Gen 9 repeat-call command identity differs at {move}')


PROGRAMS = ((picker_code, TORQUES), (instruct_code, RULES[INSTRUCT]), (sleep_mask_code, None))


def _owner(rom):
    _dependencies(rom)
    addresses = {}
    for site, before, (program, moves) in zip(HOOKS, BEFORE, PROGRAMS):
        offset = rom.pointer(site + 4) - 1
        address = GBA_BASE + offset
        payload = _body(program, address, moves)
        if (offset & 3 or (offset, offset + len(payload)) not in rom.allocations
                or rom.read(offset, len(payload)) != payload
                or rom.read(site, len(before)) != _hook(address, len(before))):
            raise RomError(f'Gen 9 repeat-call complete runtime differs at {site:#x}')
        addresses[site] = address
    if len(set(addresses.values())) != len(addresses):
        raise RomError('Gen 9 repeat-call allocations overlap')
    return addresses


def authorize(rom):
    _source(rom)
    for site, before in zip(HOOKS, BEFORE):
        end = site + len(before)
        if not rom._writable(site, end):
            rom.authorize(site, end, 'Gen 9 native repeat and random move-call restrictions')


def approved_references(rom):
    try:
        return {site + 4: address + 1 for site, address in _owner(rom).items()}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    try:
        if tuple(rom.read(site, len(raw)) for site, raw in zip(HOOKS, BEFORE)) != BEFORE:
            _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Gen 9 repeat-call restrictions: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    _verify_rules(project)
    if tuple(rom.read(site, len(raw)) for site, raw in zip(HOOKS, BEFORE)) != BEFORE:
        raise RomError('Gen 9 repeat-call restrictions require untouched command hooks')
    sizes = [len(_body(program, 0, moves)) for program, moves in PROGRAMS]
    with rom.transaction('Apply native Sleep Talk, Assist and Instruct restrictions'):
        for site, before, (program, moves), size in zip(HOOKS, BEFORE, PROGRAMS, sizes):
            offset = _allocate_best(rom, size, 0, len(rom.data))
            address = GBA_BASE + offset
            rom.write(offset, _body(program, address, moves))
            rom.write(site, _hook(address, len(before)))
        _owner(rom)
    return {'moves': {key: list(moves) for key, moves in RULES.items()}, 'bytes': sum(sizes), 'extra_ram': 0}
