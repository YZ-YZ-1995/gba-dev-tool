"""Use the actual Encore move when the native engine compares priorities."""

import hashlib
from pathlib import Path
import struct

from . import native_upper_hand
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


HOOK = 0x1D497E0
BEFORE = bytes.fromhex('f7b50d000600b121')
ORDER_RETURNS = (0x09D49AC1, 0x09D49ACB)
UPPER_HAND_RETURN = GBA_BASE + native_upper_hand.FIRST + 0x41
PROTECT, DISABLE, BATTLE_MONS, LOCKED_MOVES = 0x0202433C, 0x020242BC, 0x02024084, 0x02024268
LOCKED_STATUS = 0x00401000
STRUGGLE = 165
DEPENDENCIES = ((0x1D49A84, 0x1D49AD0), (0x3E146, 0x3E254))
RULES = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/battle_main.c'
RULES_SHA256 = '2d00729bf89dbcd215b611e5793818677c42b4f935fd8737b93e74e88f0c34c6'


def program(select_at):
    # Entry receives the queried move in R0 and its battler in R1. Only the
    # native order comparison and Upper Hand ask about a pending selected move.
    return _assemble([
        ('h', 0xB53E, 0x4672),
        ('ldr', 3, ORDER_RETURNS[0]), ('h', 0x429A), ('b', 0, 'selection'),
        ('ldr', 3, ORDER_RETURNS[1]), ('h', 0x429A), ('b', 0, 'selection'),
        ('ldr', 3, UPPER_HAND_RETURN), ('h', 0x429A), ('b', 1, 'native'),
        ('label', 'selection'), *_call(select_at),
        ('label', 'native'), ('h', 0xBC3E, 0xBC08, 0x469E, *struct.unpack('<4H', BEFORE)),
        *_jump(GBA_BASE + HOOK + len(BEFORE)), ('label', 'call'), ('h', 0x4718),
    ])


def select():
    return _assemble([
        ('h', 0x2903), ('b', 8, 'done'), ('h', 0x2800 | STRUGGLE), ('b', 0, 'done'),
        ('h', 0x221C, 0x434A), ('ldr', 3, DISABLE), ('h', 0x189B, 0x88DC, 0x7B1D, 0x2C00),
        ('b', 0, 'done'),
        # Forced Struggle still wins over a remembered Encore move.
        ('ldr', 3, PROTECT), ('h', 0x010A, 0x5C9B, 0x075B), ('b', 5, 'check_slot'),
        ('h', 0x2000 | STRUGGLE, 0x4770),
        ('label', 'check_slot'), ('h', 0x2D03), ('b', 8, 'done'),
        ('h', 0x2258, 0x434A), ('ldr', 3, BATTLE_MONS), ('h', 0x18D2, 0x006D, 0x1955, 0x89AB, 0x42A3),
        ('b', 1, 'done'),
        # Recharge and multi-turn locks already take precedence at execution.
        ('h', 0x3250, 0x6812), ('ldr', 3, LOCKED_STATUS), ('h', 0x421A), ('b', 0, 'encore'),
        ('h', 0x004A), ('ldr', 3, LOCKED_MOVES), ('h', 0x5A9B, 0x2B00), ('b', 0, 'encore'),
        ('h', 0x001C), ('label', 'encore'), ('h', 0x0020), ('label', 'done'), ('h', 0x4770),
    ])


def hook(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE:
        raise RomError('Champions Encore requires the verified native priority entry')
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'Champions Encore turn priority')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.read(start, end - start) != rom.source[start:end]
                                          for start, end in DEPENDENCIES):
        raise RomError('Champions Encore native selection or action callers differ')
    if rom.read(0x1D4994C, 4) != rom.read(0x1CC, 4) or not native_upper_hand.approved_references(rom):
        raise RomError('Champions Encore requires the installed native move table and Upper Hand owner')


def owner(rom):
    _dependencies(rom)
    at = rom.pointer(HOOK + 4) - 1
    select_at = rom.pointer(at + len(program(GBA_BASE)) - 8) - 1
    if rom.read(HOOK, len(BEFORE)) != hook(at):
        raise RomError('Champions Encore priority runtime differs')
    for start, raw in ((at, program(GBA_BASE + select_at)), (select_at, select())):
        if start & 3 or (start, start + len(raw)) not in rom.allocations or rom.read(start, len(raw)) != raw:
            raise RomError('Champions Encore priority runtime differs')
    return at, select_at


def approved_references(rom):
    try:
        at, select_at = owner(rom)
        payload = program(GBA_BASE + select_at)
        # Upper Hand's native return address is a comparison literal.
        return {at + offset: UPPER_HAND_RETURN for offset in range(0, len(payload) - 3, 4)
                if struct.unpack_from('<I', payload, offset)[0] == UPPER_HAND_RETURN}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if rom.read(HOOK, len(BEFORE)) == BEFORE:
        return []
    try:
        owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Encore priority: {error}'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    rules = RULES.read_bytes()
    if (hashlib.sha256(rules).hexdigest() != RULES_SHA256
            or b'volatiles.encoredMove != MOVE_NONE && GetConfig(B_ENCORE_PRIORITY) >= GEN_CHAMPIONS' not in rules):
        raise RomError('Pinned Champions Encore priority rule differs')
    if rom.read(HOOK, len(BEFORE)) != BEFORE:
        raise RomError('Champions Encore requires the original priority entry')
    choose = select()
    with rom.transaction('Use the forced Encore move for Champions turn priority'):
        select_at = _allocate_best(rom, len(choose), 0, len(rom.data))
        raw = program(GBA_BASE + select_at)
        at = _allocate_best(rom, len(raw), 0, len(rom.data))
        rom.write(select_at, choose)
        rom.write(at, raw)
        rom.write(HOOK, hook(at))
        owner(rom)
    return {'hook': HOOK, 'runtime': at, 'select': select_at, 'bytes': len(raw) + len(choose), 'extra_ram': 0}
