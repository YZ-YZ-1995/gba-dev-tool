"""Read-only native save experiments. Only emulated RAM/flash are mutated."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "artifacts/research_lib"))
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

ROM = (ROOT / "workspace/default/base.gba").read_bytes()
BASE = 0x08000000
SB1, SB2, STORAGE = 0x02025A00, 0x02024A64, 0x02029808
EXTRA, CURSOR, BUFFER = 0x0203CF64, 0x02024064, 0x02035000
RAM_LOCATIONS = 0x03006220
STOP = 0x03007E00
SIZES = [struct.unpack_from("<H", ROM, 0x5CDC00 + i * 4 + 2)[0] for i in range(14)]


class Experiment:
    def __init__(self, flash=None):
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpu.mem_map(BASE, len(ROM))
        self.cpu.mem_write(BASE, ROM)
        self.cpu.mem_map(0x02000000, 0x40000)
        self.cpu.mem_map(0x03000000, 0x8000)
        self.flash = {} if flash is None else dict(flash)
        self.flash_calls = []
        self.erase_calls = 0
        self.program_byte_calls = 0
        self.cpu.hook_add(UC_HOOK_CODE, self._write_flash, begin=BASE + 0x152908, end=BASE + 0x152908)
        self.cpu.hook_add(UC_HOOK_CODE, self._read_flash, begin=BASE + 0x15314C, end=BASE + 0x15314C)
        self.cpu.hook_add(UC_HOOK_CODE, self._erase_flash, begin=BASE + 0x2E70D4, end=BASE + 0x2E70D4)
        self.cpu.hook_add(UC_HOOK_CODE, self._program_byte, begin=BASE + 0x2E70DC, end=BASE + 0x2E70DC)
        for addr, val in [(0x03005D8C, SB1), (0x03005D90, SB2), (0x03005D94, STORAGE), (0x03006204, BUFFER)]:
            self.word(addr, val)
        self.call(0x153190)

    def word(self, addr, value):
        self.cpu.mem_write(addr, struct.pack("<I", value))

    def _return(self, value):
        self.cpu.reg_write(UC_ARM_REG_R0, value)
        self.cpu.reg_write(UC_ARM_REG_PC, self.cpu.reg_read(UC_ARM_REG_LR))

    def _write_flash(self, cpu, address, size, data):
        sector, source = cpu.reg_read(UC_ARM_REG_R0), cpu.reg_read(UC_ARM_REG_R1)
        self.flash[sector] = bytes(cpu.mem_read(source, 4096))
        self.flash_calls.append(["write", sector])
        self._return(1)

    def _read_flash(self, cpu, address, size, data):
        sector, dest = cpu.reg_read(UC_ARM_REG_R0), cpu.reg_read(UC_ARM_REG_R1)
        cpu.mem_write(dest, bytes(self.flash.get(sector, bytes([0xFF]) * 4096)))
        self.flash_calls.append(["read", sector])
        self._return(1)

    def _erase_flash(self, cpu, address, size, data):
        self.flash[cpu.reg_read(UC_ARM_REG_R0)] = bytearray([0xFF]) * 4096
        self.erase_calls += 1
        self._return(0)

    def _program_byte(self, cpu, address, size, data):
        sector = cpu.reg_read(UC_ARM_REG_R0)
        offset, value = cpu.reg_read(UC_ARM_REG_R1), cpu.reg_read(UC_ARM_REG_R2)
        if not 0 <= offset < 4096:
            raise ValueError(f"program offset {offset:#x}")
        existing = self.flash.setdefault(sector, bytearray([0xFF]) * 4096)
        if isinstance(existing, bytes):
            existing = self.flash[sector] = bytearray(existing)
        existing[offset] &= value & 0xFF
        self.program_byte_calls += 1
        self._return(0)

    def call(self, offset, *args):
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            self.cpu.reg_write(reg, value)
        self.cpu.reg_write(UC_ARM_REG_SP, 0x03007D00)
        self.cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.cpu.emu_start(BASE + offset + 1, STOP, count=4_000_000)
        if self.cpu.reg_read(UC_ARM_REG_PC) != STOP:
            raise RuntimeError(f"instruction budget exhausted at {self.cpu.reg_read(UC_ARM_REG_PC):08X}")
        return self.cpu.reg_read(UC_ARM_REG_R0)

    def read(self, addr, size):
        return bytes(self.cpu.mem_read(addr, size))

    def counter(self):
        return struct.unpack("<I", self.read(CURSOR, 4))[0]
