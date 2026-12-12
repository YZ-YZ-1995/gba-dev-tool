"""Keep Champions freeze attempts by party slot and reuse the native thaw script."""

import hashlib
import struct

from . import battle_party_tail as tail, champions_paralysis, native_cud_chew as cud
from . import native_rage_fist as rage
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


TURN, SET_STATUS = 0x1D56D54, 0x1D58408
TURN_BEFORE = bytes.fromhex('6420eef709fb1328')
STATUS_BEFORE = bytes.fromhex('f0b585b003925822')
HOOKS = ((TURN, TURN_BEFORE), (SET_STATUS, STATUS_BEFORE))
SIZE, ATTEMPTS = 0x15C, 0x150
SLOT_DELTA = ATTEMPTS - tail.HITS
THAW_LIST = 0x09D56F20
NATIVE_THAW = 0x09D56D5F
NATIVE_FROZEN = 0x09D56D7B
END_STATUS = GBA_BASE + SET_STATUS + len(STATUS_BEFORE) + 1
RNG = 0x09D4536D


def action(slot):
    # The native attack canceller's SP+12 holds the attacker index. Self-thaw
    # moves use the same list as the original failure branch.
    return _assemble([
        ('h', 0xB410), ('ldr', 0, 0x020241EA), ('h', 0x8800),
        ('ldr', 1, THAW_LIST), ('h', 0x6809), *_call(0x09D5F041),
        ('h', 0x2800), ('b', 1, 'thaw'),
        ('h', 0x9804), *_call(slot), ('h', 0x0004, 0x2C00),
        ('b', 0, 'roll'), ('h', 0x3400 | SLOT_DELTA),
        ('label', 'roll'), ('h', 0x2004), *_call(RNG),
        ('h', 0x2800), ('b', 0, 'thaw'), ('h', 0x2C00), ('b', 0, 'frozen'),
        ('h', 0x7820, 0x2802), ('b', 2, 'thaw'), ('h', 0x3001, 0x7020),
        ('label', 'frozen'), ('h', 0xBC10), *_jump(NATIVE_FROZEN),
        ('label', 'thaw'), ('h', 0xBC10), *_jump(NATIVE_THAW),
        ('label', 'call'), ('h', 0x4718),
    ])


def reset(slot):
    # Native SetNonVolatileStatus takes the target battler and status mask.
    return _assemble([
        ('h', 0x2920), ('b', 1, 'native'), ('h', 0xB507), *_call(slot),
        ('h', 0x2800), ('b', 0, 'restore'), ('h', 0x3000 | SLOT_DELTA, 0x2100, 0x7001),
        ('label', 'restore'), ('h', 0xBC0F, 0x469E),
        ('label', 'native'), ('h', *struct.unpack('<4H', STATUS_BEFORE)), *_jump(END_STATUS),
        ('label', 'call'), ('h', 0x4718),
    ])


def _layout(rom):
    if not rage.approved_native_dependency(rom):
        raise RomError('Freeze attempts require the existing native party-slot mapper')
    slot, _ = rage._runtime(rom)
    return action(GBA_BASE + slot + 1), reset(GBA_BASE + slot + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Champions freeze requires the verified base ROM')
    for site, before in HOOKS:
        if rom.source[site:site + len(before)] != before:
            raise RomError('Champions freeze native hook differs')
        if not rom._writable(site, site + len(before)):
            rom.authorize(site, site + len(before), 'Champions freeze attempts by party slot')


def _owner(rom):
    if cud.storage_size(rom) < SIZE:
        raise RomError('Champions freeze battle storage differs')
    addresses = tuple(rom.pointer(site + 4) - 1 for site, _ in HOOKS)
    for (site, before), address, code in zip(HOOKS, addresses, _layout(rom)):
        if ((address, address + len(code)) not in rom.allocations
                or rom.read(site, len(before)) != rage.hook(site, address)
                or rom.read(address, len(code)) != code):
            raise RomError('Champions freeze native hook or allocation differs')
    return addresses


def validate(project):
    rom = project.rom
    try:
        if all(rom.read(site, len(before)) == before for site, before in HOOKS):
            if cud.storage_size(rom) < SIZE:
                return []
            raise RomError('Champions freeze storage requires its complete runtime')
        _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    rules = champions_paralysis.RULES.read_bytes()
    size = cud.storage_size(rom)
    if size == 0x150:
        from .native_zero_to_hero import _owner as hero_owner
        hero_owner(rom)
    if (hashlib.sha256(rules).hexdigest() != champions_paralysis.RULES_SHA256
            or b'GEN_CHAMPIONS ? 25 : 20' not in rules
            or b'->freezeTurns < 2' not in rules
            or size not in (cud.SIZE, 0x150)
            or any(rom.read(site, len(before)) != before for site, before in HOOKS)):
        raise RomError('Champions freeze requires its pinned rule and native status hooks')
    storage = rom.pointer(tail.HOOK + 4) - 1
    codes = _layout(rom)
    with rom.transaction('Apply Champions freeze chance and frozen-turn cap'):
        rom.write(storage, cud.storage_entry(SIZE))
        for (site, _), code in zip(HOOKS, codes):
            address = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(address, code)
            rom.write(site, rage.hook(site, address))
        _owner(rom)
    return {'thaw_chance_percent': 25, 'max_frozen_actions': 2,
            'attempts_offset': ATTEMPTS, 'battle_storage': SIZE}
