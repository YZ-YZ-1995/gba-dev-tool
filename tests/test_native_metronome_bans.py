import os
import struct
import unittest
from pathlib import Path

from gba_tool import native_metronome_bans as bans
from gba_tool.rocky_payload import _bl
from gba_tool.rom import GBA_BASE
import unicorn as uc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R6


class NativeMetronomeBansTests(unittest.TestCase):
    @staticmethod
    def candidate():
        installed = os.environ.get('UE56_METRONOME_ROM')
        if not installed:
            # Fall back to the newest archived delivery, which already carries
            # the installed ban table, so the check runs without manual setup.
            from gba_tool.rom_profiles import discover_latest_delivery
            published = discover_latest_delivery()
            if published is None:
                raise unittest.SkipTest(
                    'Needs a ROM with the metronome ban table installed: set UE56_METRONOME_ROM '
                    'or keep an archived delivery under artifacts/ue56-next*-development')
            installed = str(published)
        rom = bytearray(Path(installed).read_bytes())
        hook = _bl(GBA_BASE + bans.HOOK, GBA_BASE + bans.TABLE)
        if installed:
            assert rom[bans.HOOK:bans.HOOK + 4] == hook
            assert rom[bans.TABLE:bans.TABLE + len(bans.payload())] == bans.payload()
        else:
            assert rom[bans.HOOK:bans.HOOK + 4] == bans.CALL
            rom[bans.TABLE:bans.TABLE + len(bans.payload())] = bans.payload()
            rom[bans.HOOK:bans.HOOK + 4] = hook
        return rom

    def test_all_native_move_ids_and_shared_suffix(self):
        rom = self.candidate()
        self.assertEqual(rom[bans.TABLE + 120:bans.TABLE + 132], bans.SHARED_SUFFIX)

        cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        cpu.mem_map(GBA_BASE, 0x2000000)
        cpu.mem_write(GBA_BASE, bytes(rom))
        cpu.reg_write(UC_ARM_REG_LR, GBA_BASE + bans.HOOK + 5)
        expected = set(bans.ORIGINAL + bans.ADDED)
        maximum = struct.unpack_from('<I', rom, 0x1D53DAC)[0]
        for move in range(1, maximum + 1):
            cpu.reg_write(UC_ARM_REG_R0, move)
            cpu.reg_write(UC_ARM_REG_R1, GBA_BASE + bans.TABLE)
            cpu.emu_start((GBA_BASE + bans.HOOK) | 1, GBA_BASE + bans.HOOK + 4, count=600)
            self.assertEqual(cpu.reg_read(UC_ARM_REG_R0), int(move in expected), move)

    def test_native_random_selection_retries_banned_moves(self):
        rom = self.candidate()
        for first, second in ((944, 946), (68, 33)):
            cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
            cpu.mem_map(GBA_BASE, 0x2000000)
            cpu.mem_write(GBA_BASE, bytes(rom))
            cpu.mem_map(0x02000000, 0x40000)
            cpu.reg_write(UC_ARM_REG_R6, 0)
            rolls = [first - 1, second - 1]
            def rng(machine, address, size, _):
                if address == 0x09D4536C:
                    machine.reg_write(UC_ARM_REG_R0, rolls.pop(0))
                    machine.reg_write(UC_ARM_REG_PC, machine.reg_read(UC_ARM_REG_LR))
            cpu.hook_add(uc.UC_HOOK_CODE, rng)
            cpu.emu_start(0x09D53D41, 0x09D53D7E, count=1000)
            self.assertEqual(rolls, [])
            self.assertEqual(struct.unpack('<H', cpu.mem_read(0x020241EA, 2))[0], second)

    def test_reference_and_allocation_guards(self):
        from types import SimpleNamespace
        from gba_tool.rom import RomError
        source = Path('workspace/default/base.gba').read_bytes()
        rom = self.candidate()
        bans._check_references(rom, source)
        for bank in (0x08000000, 0x0A000000, 0x0C000000):
            copy = bytearray(rom)
            struct.pack_into('<I', copy, 0x10000, bank + bans.TABLE)
            with self.assertRaises(RomError):
                bans._check_references(copy, source)
        with self.assertRaises(RomError):
            bans._check_allocations(SimpleNamespace(allocations=[(bans.TABLE - 1, bans.TABLE + 1)]))


if __name__ == '__main__':
    unittest.main()
