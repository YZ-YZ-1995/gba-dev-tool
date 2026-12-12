"""Copy and inspect native party records for battle regression fixtures."""

import struct

from gba_tool import native_zero_to_hero as hero
import test_native_revival_blessing as harness
from test_native_revival_blessing import call, get, put


STATE = 0x02030000 + hero.STATE
OLD_STATE = 0x02034000
ABILITIES, ATTACKER, POSITIONS = 0x0203F000, 0x0202420B, 0x02024076
COMMANDS, STEP, STEP_RETURN = 0x02020004, 0x0803DE18, 0x0803DE2A
CONTROLLER, CALCULATE_STATS = 0x08057504, 0x08068D0C
LEVEL_FIELDS_BEGIN, LEVEL_FIELDS_END = 0x09D5AF58, 0x09D5AFA6
PARTY_SIZE = 100


def record(machine, species, slot, *, enemy=False, level=39, mint=0, hyper=0):
    ptr = harness.mon(machine, slot, species=species, hp=58, maximum=131, enemy=enemy)
    data = bytearray(machine.mem_read(ptr, PARTY_SIZE))
    struct.pack_into('<I', data, 36, 5 * level ** 3 // 4)
    for field in range(6):
        data[56 + field] = (field * 17 + 10) % 253
    struct.pack_into('<I', data, 72, sum(((field * 13 + 10) % 32) << (5 * field) for field in range(6)))
    struct.pack_into('<H', data, 28, sum(struct.unpack_from('<24H', data, 32)) & 0xFFFF)
    data[30], data[31] = hyper, mint
    machine.mem_write(ptr, bytes(data))
    call(machine, CALCULATE_STATS, ptr)
    return ptr


def battle_stats(machine, battler=0):
    return struct.unpack('<6H', machine.mem_read(hero.MONS + battler * 88, 12))


def refresh_battle_mon(machine, party, battler, index):
    # Seed the original active combatant (the subsequent switches are native).
    put(machine, ATTACKER, battler, '<B')
    put(machine, hero.INDEXES + 2 * battler, index, '<H')
    put(machine, ABILITIES + 2 * battler, hero.ABILITY, '<H')
    base = hero.MONS + 88 * battler
    put(machine, base, call(machine, hero.GET_MON_DATA, party, 11, 0), '<H')
    machine.mem_write(base + 2, bytes(machine.mem_read(party + 90, 10)))
    put(machine, base + 0x28, get(machine, party + 86, '<H'), '<H')
    put(machine, base + 0x2C, get(machine, party + 88, '<H'), '<H')


def step(machine):
    call(machine, STEP, end=STEP_RETURN)
    return get(machine, hero.SCRIPT)


def set_commands(machine, commands):
    machine.mem_write(COMMANDS, commands)
    put(machine, hero.SCRIPT, COMMANDS)


def expected_stats(machine, ptr):
    # An independent native oracle using a separate emulator's base-stat row
    # with Hero data. The production module cannot do this to the ROM image.
    before = bytes(machine.mem_read(ptr, PARTY_SIZE))
    calc_row = 0x02021000
    machine.mem_write(calc_row, before)
    stats = get(machine, 0x080001BC) + hero.SPECIES * 28
    original = bytes(machine.mem_read(stats, 6))
    try:
        machine.mem_write(stats, hero.HERO_STATS)
        call(machine, CALCULATE_STATS, calc_row)
        return (hero.SPECIES, *struct.unpack('<5H', machine.mem_read(calc_row + 90, 10)))
    finally:
        machine.mem_write(stats, original)
