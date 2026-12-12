"""Official damage and recovery rules for the already installed Gen 9 moves."""

import struct

from . import battle_party_tail, native_comeuppance, native_glaive_rush, native_matcha_gotcha
from .adapters import encode_text
from .dragonize import _allocate_best, veneer
from .native_cud_chew import storage_entry
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


LABEL = 'Official rules: move damage and recovery'
STORAGE = 0x188
STORAGE_SIZE = 0x198
BATTLE = battle_party_tail.BATTLE_POINTER
ATTACKER, POSITIONS = 0x0202420B, 0x02024076
PHYSICAL, SPECIAL = 0x1D54B7C, 0x1D54BB4
TURN_RESET, SWITCH_RESET, DRAIN = 0x3D5EC, 0x3A798, 0x1D569A4
HOOKS = {
    PHYSICAL: bytes.fromhex('9a604a6002789442'),
    SPECIAL: bytes.fromhex('2a48da608a600278'),
    TURN_RESET: bytes.fromhex('30780001c2190021'),
    SWITCH_RESET: bytes.fromhex('e748017858204843'),
    DRAIN: bytes.fromhex('2f68781c7043009b'),
}
GLAIVE_TEXT = '下次行动前受击必中。{换行}常规伤害加倍。'
COMEUPPANCE_TEXT = '返还本回合最后一次{换行}对手招式伤害的1.5倍。'


def _absolute(target):
    return struct.pack('<HHI', 0x4800, 0x4700, target | 1)


def _remember():
    # Store HP actually lost and source together. The native category ledgers
    # must remain available for Counter and Mirror Coat, even after an ally hits.
    return _assemble([
        ('h', 0x2800), ('b', 0, 'done'), ('h', 0x2903), ('b', 8, 'done'),
        ('h', 0x2A03), ('b', 8, 'done'), ('h', 0xB430), ('ldr', 3, POSITIONS),
        ('h', 0x5C5C, 0x5C9D, 0x406C, 0x07E4), ('b', 4, 'store'),
        ('b', 14, 'restore'), ('label', 'store'), ('ldr', 3, BATTLE),
        ('h', 0x681B, 0x2B00), ('b', 0, 'restore'), ('ldr', 4, STORAGE),
        ('h', 0x191B, 0x0092, 0x0409, 0x4308, 0x5098),
        ('label', 'restore'), ('h', 0xBC30), ('label', 'done'), ('h', 0x4770),
    ])


def _on_hit(remember, *, special):
    return _assemble([
        ('h', *((0x60DA, 0x608A) if special else (0x609A, 0x604A)), 0xB404),
        ('ldr', 0, ATTACKER), ('h', 0x7802, 0x4294), ('b', 1, 'source'),
        ('h', 0x7842), ('label', 'source'), ('h', 0xB40E, 0x9803, 0x0011, 0x0022),
        *_call(remember), ('h', 0xBC0E, 0xB001),
        ('ldr', 0, 0x09D54BC3 if special else 0x09D54B97), ('h', 0x4700),
        ('label', 'call'), ('h', 0x4718),
    ])


def _clear():
    return _assemble([
        ('h', 0x2803), ('b', 8, 'done'), ('ldr', 1, BATTLE),
        ('h', 0x6809, 0x2900), ('b', 0, 'done'), ('ldr', 2, STORAGE),
        ('h', 0x1889, 0x0080, 0x2200, 0x500A),
        ('label', 'done'), ('h', 0x4770),
    ])


def _on_turn(clear):
    return _assemble([
        ('h', 0x7830), *_call(clear), ('h', 0x7830, 0x0100, 0x19C2, 0x2100),
        ('ldr', 3, GBA_BASE + TURN_RESET + 9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _on_switch(clear):
    return _assemble([
        ('ldr', 0, 0x02024064), ('h', 0x7800), *_call(clear),
        ('ldr', 0, 0x02024064), ('h', 0x7801, 0x2058, 0x4348),
        ('ldr', 3, GBA_BASE + SWITCH_RESET + 9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _select(prior):
    # The original dispatch still handles Counter, Mirror Coat and Metal Burst.
    # Comeuppance supplies the exact source and amount to its existing 150% branch.
    return _assemble([
        ('h', 0x9800), ('ldr', 2, native_comeuppance.MOVE), ('h', 0x4290),
        ('b', 0, 'current'), ('ldr', 3, prior | 1), ('h', 0x4718),
        ('label', 'current'), ('h', 0xBC08), ('ldr', 1, BATTLE),
        ('h', 0x6809, 0x2900), ('b', 0, 'failed'), ('ldr', 2, STORAGE),
        ('h', 0x1889), ('ldr', 0, ATTACKER), ('h', 0x7800, 0x2803),
        ('b', 8, 'failed'), ('h', 0x0080, 0x5809, 0x2900), ('b', 0, 'failed'),
        ('h', 0x0C0F, 0x0409, 0x0C09, 0x9101),
        ('ldr', 3, 0x09D6498F), ('h', 0x4718),
        ('label', 'failed'), ('ldr', 3, 0x09D64967), ('h', 0x4718),
    ])


def _recover():
    # Use the battle's actual HP loss, then let the native Big Root and minimum
    # healing branches run. Other drains retain the exact displaced sequence.
    return _assemble([
        ('ldr', 0, 0x020241EA), ('h', 0x8800), ('ldr', 1, native_matcha_gotcha.MOVE),
        ('h', 0x4288), ('b', 1, 'old'), ('h', 0x682C, 0x3401, 0x0864),
        ('ldr', 1, 0x09D569CD), ('h', 0x4708),
        ('label', 'old'), ('h', 0x682F, 0x1C78, 0x4370, 0x9B00),
        ('ldr', 1, 0x09D569AD), ('h', 0x4708),
    ])


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at + 8] != raw for at, raw in HOOKS.items()):
        raise RomError('Official move rules require the verified native engine')
    for at in HOOKS:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'Official native move rules')


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(at, 8) != raw for at, raw in HOOKS.items()):
        raise RomError('Official move hooks do not have their reviewed predecessor')
    owner = rom.pointer(battle_party_tail.HOOK + 4) - 1
    existing = rom.read(owner, len(storage_entry()))
    predecessor = storage_entry(0x180)
    if existing[2:] != predecessor[2:] or existing[:2] not in (b'\xc0\x20', b'\xc4\x20'):
        raise RomError('Official move rules require the reviewed battle allocation')
    old = rom.pointer(native_comeuppance.HOOK + 8) - 1
    if (rom.read(native_comeuppance.HOOK, 12) != veneer(GBA_BASE + old)
            or rom.read(old, len(native_comeuppance.entry())) != native_comeuppance.entry()):
        raise RomError('Official move rules require the reviewed Comeuppance dispatcher')
    descriptions = project.move_addition.offset('descriptions')
    glaive_cell = descriptions + (native_glaive_rush.MOVE - 1) * 4
    if rom.read(rom.pointer(glaive_cell), len(encode_text(native_glaive_rush.DESCRIPTION))) != encode_text(native_glaive_rush.DESCRIPTION):
        raise RomError('Official move rules require the reviewed Glaive Rush text')

    with rom.transaction(LABEL):
        def write(data):
            target = _allocate_best(rom, len(data), 0, len(rom.data))
            rom.write(target, data)
            return GBA_BASE + target

        rom.write(owner, bytes((STORAGE_SIZE // 2, 0x20)))
        remember, clear = write(_remember()), write(_clear())
        code = {
            PHYSICAL: _on_hit(remember, special=False),
            SPECIAL: _on_hit(remember, special=True),
            TURN_RESET: _on_turn(clear),
            SWITCH_RESET: _on_switch(clear),
            DRAIN: _recover(),
        }
        for at, routine in code.items():
            rom.write(at, _absolute(write(routine)))
        rom.write(native_comeuppance.HOOK, veneer(write(_select(GBA_BASE + old))))
        for move, text in ((native_glaive_rush.MOVE, GLAIVE_TEXT), (native_comeuppance.MOVE, COMEUPPANCE_TEXT)):
            cell = descriptions + (move - 1) * 4
            rom.write_pointer(cell, write(encode_text(text)) - GBA_BASE)

    return {'comeuppance': native_comeuppance.MOVE, 'glaive_rush': native_glaive_rush.MOVE,
            'matcha_gotcha': native_matcha_gotcha.MOVE, 'battle_storage_bytes': STORAGE_SIZE}
