"""Exercise the native Revival Blessing interpreter and controllers in memory."""

import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn import arm_const as arm

from gba_tool import native_revival_blessing as revival
from gba_tool.rom import GBA_BASE

STOP = 0x03007FF0
RAM_BATTLE = 0x02034000
BATTLE_MON = 0x02024084


def put(cpu, address, value, fmt='<I'):
    cpu.mem_write(address, struct.pack(fmt, value))


def get(cpu, address, fmt='<I'):
    return struct.unpack(fmt, cpu.mem_read(address, struct.calcsize(fmt)))[0]


def call(cpu, address, *args, end=STOP, count=100_000):
    for reg, value in zip((arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2,
                           arm.UC_ARM_REG_R3), args):
        cpu.reg_write(reg, value)
    cpu.reg_write(arm.UC_ARM_REG_SP, 0x03007D00)
    cpu.reg_write(arm.UC_ARM_REG_LR, STOP | 1)
    cpu.emu_start(address | 1, end, count=count)
    actual = cpu.reg_read(arm.UC_ARM_REG_PC)
    if actual != end:
        raise AssertionError(f'Call {address:#x} stopped at {actual:#x} instead of {end:#x}')
    return cpu.reg_read(arm.UC_ARM_REG_R0)


def mon(cpu, slot, species=25, hp=0, maximum=101, egg=False, enemy=False):
    data = bytearray(100)
    data[19] = 6 if egg else 2
    data[84] = 5
    struct.pack_into('<H', data, 32, species)
    if egg:
        struct.pack_into('<I', data, 72, 1 << 30)
    checksum = sum(struct.unpack('<24H', data[32:80])) & 0xFFFF
    struct.pack_into('<H', data, 28, checksum)
    struct.pack_into('<2H', data, 86, hp, maximum)
    address = (revival.ENEMY if enemy else revival.PLAYER) + slot * len(data)
    cpu.mem_write(address, bytes(data))
    return address


def bios_transfer(cpu, interrupt, user_data):
    pc = cpu.reg_read(arm.UC_ARM_REG_PC)
    swi = get(cpu, pc - 2, '<B')
    if interrupt != 2 or swi not in (0x0B, 0x0C):
        raise AssertionError(f'Unexpected BIOS call {swi:#x} at {pc:#x}')
    source = cpu.reg_read(arm.UC_ARM_REG_R0)
    target = cpu.reg_read(arm.UC_ARM_REG_R1)
    control = cpu.reg_read(arm.UC_ARM_REG_R2)
    size = 4 if swi == 0x0C or control & (1 << 26) else 2
    count = control & 0x1FFFFF
    if swi == 0x0C:
        count = (count + 7) & ~7
    fill = bool(control & (1 << 24))
    data = bytes(cpu.mem_read(source, size if fill else count * size))
    cpu.mem_write(target, data * count if fill else data)


class NativeRevivalBlessingTests:
    def cpu(self, *, actor=0, flags=8):
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for start, size in ((0, 0x4000), (GBA_BASE, 0x2000000), (0x02000000, 0x40000), (0x03000000, 0x8000),
                            (0x04000000, 0x1000), (0x05000000, 0x1000), (0x06000000, 0x20000)):
            cpu.mem_map(start, size)
        cpu.mem_write(GBA_BASE, self.payload)
        cpu.hook_add(UC_HOOK_INTR, bios_transfer)
        for start, val in ((revival.BATTLE_STRUCT, RAM_BATTLE), (0x02024218, 0x02030000),
                           (0x020244A8, 0x02031000), (0x02031018, 0x02032000),
                           (0x03005D8C, 0x02033000), (0x0203F014, 0x02035000),
                           (0x020244A0, 0x02036000), (0x02031008, 0x02037000),
                           (0x0203100C, 0x02037800), (0x02031004, 0x02037C00),
                           (0x020244D0, 0x02038000), (0x02038000, 0x02038100)):
            put(cpu, start, val)
        put(cpu, 0x0202406C, 4 if flags & 1 else 2, '<B')
        put(cpu, revival.BATTLE_FLAGS, flags)
        cpu.mem_write(revival.POSITIONS, bytes(range(4)))
        for battler in range(4):
            cpu.mem_write(RAM_BATTLE + 0x60 + 3 * battler, b'\x01\x23\x45')
            index = 0 if battler < 2 else 1
            put(cpu, revival.PARTY_INDEXES + 2 * battler, index, '<H')
            base = BATTLE_MON + 88 * battler
            put(cpu, base, 25, '<H')
            for offset in (2, 4, 6, 8, 10):
                put(cpu, base + offset, 100, '<H')
            cpu.mem_write(base + 0x18, b'\x06' * 8)
            put(cpu, base + 0x28, 101, '<H')
            put(cpu, base + 0x2A, 5, '<B')
            put(cpu, base + 0x2C, 101, '<H')
        put(cpu, revival.ATTACKER, actor, '<B')
        put(cpu, 0x0202420C, actor ^ 1, '<B')
        put(cpu, revival.CURRENT_MOVE, revival.MOVE, '<H')
        put(cpu, BATTLE_MON + actor * 88 + 12, revival.MOVE, '<H')
        put(cpu, BATTLE_MON + actor * 88 + 0x24, 1, '<B')
        cpu.mem_write(0x0203F03E, b'\xFF' * 128)
        mon(cpu, 0, hp=101)
        mon(cpu, 0, hp=101, enemy=True)
        return cpu
