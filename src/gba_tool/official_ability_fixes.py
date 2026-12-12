"""Align current Gen IX ability triggers and descriptions with the cartridge rules."""

import struct

from . import ability_summary_text, battle_party_tail, native_cud_chew as cud
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


TRANSACTION = 'Official rules: correct berry consumption and clarify abilities'
FLING = 374
FLING_REMOVE = (0x09D04BAD, 0x09D04BB4)
FLING_EATER = 0x1D69FC0
FLING_EATER_BEFORE = bytes.fromhex('bb235b00984200d1')
CONSUMER_CONTINUATION = 0x09D69FCB
REPLAY_BERRIES = 0x180
DESCRIPTIONS = {
    367: '登场按己方濒死次数增威\n每次一成，最多五成。',
    378: '满HP受击效果不佳\n连击全段有效，保留免疫',
    386: '火招式结算时\n攻击或特攻按1.5倍计',
}


def _discard(standard_remove):
    # Native Fling discards the sender's item before the recipient can eat it.
    return _assemble([
        ('h', 0xB403), ('ldr', 0, cud.SCRIPT), ('h', 0x6800),
        ('ldr', 1, FLING_REMOVE[0]), ('h', 0x4288), ('b', 0, 'discard'),
        ('h', 0x3100 | (FLING_REMOVE[1] - FLING_REMOVE[0]), 0x4288), ('b', 0, 'discard'),
        ('h', 0xBC03), ('ldr', 3, standard_remove), ('h', 0x4718),
        ('label', 'discard'), ('h', 0xBC03), ('ldr', 3, 0x09D57E6D), ('h', 0x4718),
    ])


def _eater(arm):
    # This branch is reached only from the native consumed-item dispatcher.
    # Cud Chew's own replay enters at the continuation, beyond this branch.
    return _assemble([
        ('ldr', 3, FLING), ('h', 0x4298), ('b', 1, 'resume'),
        ('h', 0x784C, 0xB40F, 0x0020), ('ldr', 1, cud.LAST_ITEM),
        ('h', 0x8809), *_call(arm), ('h', 0xBC0F),
        ('label', 'resume'), ('ldr', 3, CONSUMER_CONTINUATION), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _replay_storage(blob):
    current = struct.pack('<I', cud.USED_ITEMS)
    old_index = bytes.fromhex('5c30')
    if blob.count(current) != 1 or blob.count(old_index) != 1:
        raise RomError('Cud Chew berry storage operands differ')
    return (blob.replace(current, struct.pack('<I', cud.BATTLE))
            .replace(old_index, bytes((REPLAY_BERRIES // 2, 0x30))))


def _summaries(project):
    rom = project.rom
    table = project.ability_addition.layout['descriptions']
    updates = {}
    for row in ability_summary_text._rows().values():
        ability = row['id']
        if ability not in DESCRIPTIONS:
            continue
        where, prior = row['start'], row['after']
        change = encode_text(DESCRIPTIONS[ability])
        if (rom.pointer(table + 4 * ability) != where or rom.read(where, len(prior)) != prior
                or len(change) > len(prior)):
            raise RomError(f'Ability {ability} summary replacement differs from the released text')
        updates[where] = change.ljust(len(prior), b'\xff')
    if len(updates) != len(DESCRIPTIONS):
        raise RomError('Ability summary manifest is incomplete')
    return updates


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[FLING_EATER:FLING_EATER + 8] != FLING_EATER_BEFORE):
        raise RomError('Cud Chew repair requires the reviewed native Fling path')
    if not rom._writable(FLING_EATER, FLING_EATER + 8):
        rom.authorize(FLING_EATER, FLING_EATER + 8, 'Route the recipient of a flung berry to Cud Chew')


def install(project):
    rom = project.rom
    authorize(rom)
    cud_bytes = cud._owned(rom)
    allocator = rom.pointer(battle_party_tail.HOOK + 4) - 1
    if (cud.storage_size(rom) != REPLAY_BERRIES
            or rom.read(FLING_EATER, len(FLING_EATER_BEFORE)) != FLING_EATER_BEFORE
            or any(rom.read(at - GBA_BASE, 2) != b'\x6a\x01' for at in FLING_REMOVE)):
        raise RomError('Cud Chew repair requires the current native Fling and heap paths')
    updates = _summaries(project)
    updates[allocator] = bytes(((REPLAY_BERRIES + 8) // 2, 0x20))
    updates[cud_bytes['arm']] = _replay_storage(cud.arm(GBA_BASE + cud_bytes['clock']))
    updates[cud_bytes['tick']] = _replay_storage(cud.tick(GBA_BASE + cud_bytes['clock'],
                                                          GBA_BASE + cud_bytes['replay']))
    discard = _discard(GBA_BASE + cud_bytes['removed'] + 1)
    eater = _eater(GBA_BASE + cud_bytes['arm'])
    with rom.transaction(TRANSACTION):
        discard_at = _allocate_best(rom, len(discard), 0, len(rom.data))
        eater_at = _allocate_best(rom, len(eater), 0, len(rom.data))
        updates[discard_at] = discard
        updates[eater_at] = eater
        updates[cud.REMOVE] = struct.pack('<I', GBA_BASE + discard_at + 1)
        updates[FLING_EATER] = bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + eater_at + 1)
        for location, payload in updates.items():
            rom.write(location, payload)
        if any(rom.read(location, len(payload)) != payload for location, payload in updates.items()):
            raise RomError('Official ability repair failed binary readback')
    return {'descriptions': DESCRIPTIONS, 'fling_discard': discard_at, 'fling_recipient': eater_at}
