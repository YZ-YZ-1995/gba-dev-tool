"""Execute next90's damage paths in Unicorn against the frozen ROM image."""

from hashlib import sha256
import struct

from gba_tool import native_terastal_damage as damage
from gba_tool.native_cud_chew import TERA_STORAGE_START
from gba_tool.rom import GBA_BASE
from test_native_revival_blessing import call, put
from test_native_tera_shell import fixture, type_result
from unicorn import arm_const as arm


def verify(image, routes):
    """Take ROM bytes and the absolute address map returned by core.install."""
    cpu = fixture(image)
    side = 0x02030000 + TERA_STORAGE_START
    opponent = side + 16
    action = struct.unpack_from('<I', image, damage.ACTION + 4)[0] - GBA_BASE - 1
    directory = action + len(damage._new_action(routes['stellar_clear_latch']))
    assert image[directory:directory + len(damage.MAGIC)] == damage.MAGIC
    _, stab, _, _ = damage.DIRECTORY.unpack_from(image, directory + len(damage.MAGIC))

    def set_type(address, kind, original=(0, 12)):
        cpu.mem_write(address, bytes((1, kind + 1, *original, 9)) + bytes(11))

    def multiplier(move_type, expected, live=True):
        measured = call(cpu, stab, 0, move_type, int(live))
        assert measured == expected, (move_type, expected, measured, live)

    def power(move, move_type, base, live=False):
        put(cpu, 0x03007D00, base, '<H')
        put(cpu, 0x03007D04, int(live))
        return call(cpu, 0x09D5F09C, move, move_type, 0, 1)

    multiplier(10, 0)
    set_type(side, 10)
    for move_type, expected in ((0, 6144), (10, 6144), (12, 6144), (11, 4096)):
        multiplier(move_type, expected)
    put(cpu, 0x0203F000, 91, '<H')
    multiplier(10, 8192)
    multiplier(12, 6144)
    set_type(side, 12)
    multiplier(12, 9216)
    put(cpu, 0x0203F000, 8, '<H')
    multiplier(12, 8192)

    set_type(side, 0)
    assert power(33, 0, 40) == 60
    assert power(3, 0, 15) == 15
    assert power(98, 0, 40) == 40
    set_type(side, 1)
    assert power(24, 1, 30) == 30
    set_type(side, 24)
    multiplier(10, 4915)
    multiplier(0, 8192)
    assert power(52, 10, 40) == 60
    assert call(cpu, routes['stellar_consume'], 0, 10) == 1
    multiplier(10, 4915)
    multiplier(10, 4096, live=False)
    assert power(52, 10, 40, live=True) == 60
    assert power(52, 10, 40) == 40
    call(cpu, routes['stellar_clear_latch'])
    multiplier(10, 4096)
    multiplier(11, 4915)
    assert power(938, 24, 80) == 100

    put(cpu, 0x0203F002, 0, '<H')
    assert type_result(cpu, move=938, movetype=24) == (64, 0)
    for defender_type in (0, 24):
        set_type(opponent, defender_type)
        assert type_result(cpu, move=938, movetype=24) == (128, 2)
    assert type_result(cpu, move=33, movetype=0) == (64, 0)

    # Enter the real damage command's live hit tail with the caller frame.
    for amount, flags, spent in ((55, 0, True), (0, 0, False), (55, 8, False), (55, 1, False)):
        set_type(side, 24)
        put(cpu, damage.CURRENT_MOVE, 52, '<H')
        put(cpu, damage.DAMAGE, amount)
        put(cpu, damage.FLAGS, flags, '<B')
        frame = 0x03007D00 + 20
        cpu.mem_write(frame, bytes(16) + struct.pack('<I', 0x03007FF1))
        cpu.reg_write(arm.UC_ARM_REG_R4, damage.CURRENT_MOVE)
        cpu.reg_write(arm.UC_ARM_REG_R6, 10)
        call(cpu, GBA_BASE + damage.HIT)
        multiplier(10, 4915)
        multiplier(10, 4096 if spent else 4915, live=False)
        call(cpu, routes['stellar_clear_latch'])
        multiplier(10, 4096 if spent else 4915)

    put(cpu, 0x02024084, 1318, '<H')
    assert call(cpu, routes['stellar_consume'], 0, 10) == 1
    call(cpu, routes['stellar_clear_latch'])
    multiplier(10, 4096, live=False)
    put(cpu, 0x0203F000, 379, '<H')
    multiplier(10, 4915, live=False)
    return {
        'status': 'pass', 'rom_sha256': sha256(image).hexdigest(),
        'ordinary_tera_stab': True, 'adaptability': True, 'modified_power_floor': True,
        'stellar_first_use': True, 'stellar_multi_hit_latch': True, 'no_effect_does_not_spend': True,
        'stellar_blast_base_power': 100, 'stellar_effectiveness': [64, 128],
        'terapagos_keeps_stellar_bonus': True,
    }
