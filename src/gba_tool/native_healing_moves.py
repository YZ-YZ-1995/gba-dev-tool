"""Share the existing move list between Heal Block and Triage."""

import hashlib
from pathlib import Path
import re
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

TRIAGE_HOOK = 0x1D49900
TRIAGE_BEFORE = bytes.fromhex('0c237343fb5c1a00')
HEAL_PREDICATE = 0x09D56929
TABLE, TABLE_REFS = 0x1D74030, (0x1D5694C, 0x1D893DC)
ORIGINAL = (71, 72, 202, 141, 138, 409, 532, 577, 570, 613, 734, 739, 893,
            303, 235, 256, 631, 208, 456, 275, 461, 234, 236, 392, 361, 505,
            774, 135, 156, 273, 355, 105, 629, 622, 842, 843, 927)
HEAL_BLOCK_ADDED = (648, 950, 978, 989)
TRIAGE_ADDED = (156, 256, 631, 648, 989)
# Earlier UE56 blocks some passive recovery and unused Z-Moves, along with
# ordinary healing. Keep those legacy restrictions without granting priority.
LEGACY_HEAL_BLOCK_ONLY = (275, 392, 739, 842, 843)
SOURCE_RULES = {
    'ABSORB': 71, 'MEGA_DRAIN': 72, 'RECOVER': 105, 'SOFT_BOILED': 135,
    'DREAM_EATER': 138, 'LEECH_LIFE': 141, 'REST': 156, 'GIGA_DRAIN': 202,
    'MILK_DRINK': 208, 'MORNING_SUN': 234, 'SYNTHESIS': 235, 'MOONLIGHT': 236,
    'SWALLOW': 256, 'WISH': 273, 'SLACK_OFF': 303, 'ROOST': 355, 'HEALING_WISH': 361,
    'DRAIN_PUNCH': 409, 'HEAL_ORDER': 456, 'LUNAR_DANCE': 461, 'HEAL_PULSE': 505,
    'HORN_LEECH': 532, 'PARABOLIC_CHARGE': 570, 'DRAINING_KISS': 577,
    'OBLIVION_WING': 613, 'SHORE_UP': 622, 'FLORAL_HEALING': 629, 'STRENGTH_SAP': 631,
    'PURIFY': 648, 'BOUNCY_BUBBLE': 734, 'LIFE_DEW': 774, 'JUNGLE_HEALING': 893,
    'LUNAR_BLESSING': 927, 'REVIVAL_BLESSING': 950, 'BITTER_BLADE': 978,
    'MATCHA_GOTCHA': 989,
}
IDENTITIES = {
    156: ('睡觉', 0x5D),
    256: ('吞下', 0x76),
    631: ('吸取力量', 0xB8),
    648: ('净化', 0xB4),
    950: ('复生祈祷', 0x7C),
    978: ('悔念剑', 0x18),
    989: ('刷刷茶炮', 0xD4),
}
DEPENDENCIES = (
    (0x1D498F4, 0x1D4992A),   # Original Triage and effect shortcuts
    (0x1D56928, 0x1D5694C),   # Heal Block predicate, including Leech Seed flag
    (0x1D5F040, 0x1D5F05C),   # Native u16 list lookup
    (0x1D4EE88, 0x1D4EEA6),   # Move-limitation mask
    (0x1D4F1CA, 0x1D4F1EA),   # Battle action selection
    (0x1D56F98, 0x1D56FC2),   # Action cancellation after Heal Block
)


def byte_list(moves):
    return struct.pack(f'<{len(moves) + 1}H', *moves, 0xFFFF)


def references(data, address):
    pointer = struct.pack('<I', address)
    locations = []
    position = data.find(pointer)
    while position >= 0:
        locations.append(position)
        position = data.find(pointer, position + 1)
    return tuple(locations)


def program():
    code = []
    for move in LEGACY_HEAL_BLOCK_ONLY:
        code.extend((('ldr', 0, move), ('h', 0x4286), ('b', 0, 'original')))
    code.extend([
        # r6 = selected move. r4 = accumulated priority, r7 = move table.
        ('h', 0xB510, 0x0030, 0x2100), *_call(HEAL_PREDICATE),
        ('h', 0xBC10, 0xBC08, 0x469E, 0x2800), ('b', 0, 'original'),
        ('ldr', 0, 0x09D49925), ('h', 0x4700),  # Native +3 and signed result.
        ('label', 'original'), ('h', 0x230C, 0x4373, 0x5CFB, 0x001A),
        ('ldr', 0, 0x09D49909), ('h', 0x4700),  # Displaced native effect check.
        ('label', 'call'), ('h', 0x4718),
    ])
    return _assemble(code)


def hook(at):
    return bytes.fromhex('00480047') + struct.pack('<I', GBA_BASE + at + 1)


def _rules():
    path = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f':
        raise RomError('Healing moves source rule differs')
    entries = re.split(rb'(?m)^    \[MOVE_([A-Z0-9_]+)\] =', raw)
    healing = {symbol.decode() for symbol, body in zip(entries[1::2], entries[2::2])
               if re.search(rb'\.healingMove = (TRUE|B_HEAL_BLOCKING >= GEN_6),', body)}
    pinned_ids = set(SOURCE_RULES.values())
    if (healing != set(SOURCE_RULES)
            or set(HEAL_BLOCK_ADDED) != pinned_ids.difference(ORIGINAL)
            or set(LEGACY_HEAL_BLOCK_ONLY) != set(ORIGINAL).difference(pinned_ids)):
        raise RomError('Native and pinned healing move classifications differ')


def authorize(rom):
    base = byte_list(ORIGINAL)
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[TRIAGE_HOOK:TRIAGE_HOOK + 8] != TRIAGE_BEFORE
            or rom.source[TABLE:TABLE + len(base)] != base
            or references(rom.source, GBA_BASE + TABLE) != TABLE_REFS):
        raise RomError('Healing moves require the verified native source and table references')
    _rules()
    for start, size in ((TRIAGE_HOOK, 8), *((site, 4) for site in TABLE_REFS)):
        if not rom._writable(start, start + size):
            rom.authorize(start, start + size, 'Native Triage and Heal Block move classification')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Healing moves source fingerprint differs')
    for start, end in DEPENDENCIES:
        current = bytearray(rom.read(start, end - start))
        if start <= TRIAGE_HOOK < end:
            current[TRIAGE_HOOK - start:TRIAGE_HOOK - start + 8] = TRIAGE_BEFORE
        if current != rom.source[start:end]:
            raise RomError(f'Healing moves native dependency differs at {start:#x}')


def _owner(rom):
    _dependencies(rom)
    code = program()
    at = rom.pointer(TRIAGE_HOOK + 4) - 1
    if (at < 0 or at % 4 or (at, at + len(code)) not in rom.allocations
            or rom.read(at, len(code)) != code or rom.read(TRIAGE_HOOK, 8) != hook(at)):
        raise RomError('Triage wrapper or allocation differs')
    expected = byte_list(ORIGINAL + HEAL_BLOCK_ADDED)
    table = rom.pointer(TABLE_REFS[0])
    if (table % 4 or (table, table + len(expected)) not in rom.allocations
            or rom.read(table, len(expected)) != expected
            or references(rom.data, GBA_BASE + table) != TABLE_REFS):
        raise RomError('Heal Block table, allocation or reference set differs')
    return at, table


def approved_references(rom):
    try:
        at, table = _owner(rom)
        return {TRIAGE_HOOK + 4: GBA_BASE + at + 1,
                **{site: GBA_BASE + table for site in TABLE_REFS}}
    except (RomError, ValueError, struct.error):
        return {}


def _uninstalled(rom):
    original = struct.pack('<I', GBA_BASE + TABLE)
    return (rom.read(TRIAGE_HOOK, 8) == TRIAGE_BEFORE
            and all(rom.read(site, 4) == original for site in TABLE_REFS))


def validate(project):
    rom = project.rom
    if _uninstalled(rom):
        return []
    try:
        _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Healing moves: {error}'}]


def install(project):
    rom, moves = project.rom, project.move_addition
    authorize(rom)
    _dependencies(rom)
    if not _uninstalled(rom) or moves.layout['count'] <= max(IDENTITIES):
        raise RomError('Healing move owner or allocated move count differs')
    stats = moves.offset('stats')
    for move, (name, effect) in IDENTITIES.items():
        if (project.adapter.get_record('moves', move)['name'].strip() != name
                or rom.read(stats + move * 12, 1) != bytes((effect,))):
            raise RomError(f'Healing move {move} needs its verified name and effect')
    code, data = program(), byte_list(ORIGINAL + HEAL_BLOCK_ADDED)
    with rom.transaction('Share native Heal Block and Triage move classification'):
        table = project.native_move_traits._allocate(len(data), TABLE_REFS)
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(table, data)
        rom.write(at, code)
        for site in TABLE_REFS:
            rom.write_pointer(site, table)
        rom.write(TRIAGE_HOOK, hook(at))
        _owner(rom)
    return {'triage': list(TRIAGE_ADDED), 'heal_block': list(HEAL_BLOCK_ADDED),
            'runtime': at, 'table': table, 'bytes': len(code) + len(data)}
