"""Focused checks for the reused native sun entry and Attack path."""
import struct
import unittest

from gba_tool import orichalcum_pulse as pulse
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
import test_native_gen9_moves

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(unicorn is not None, 'Optional Unicorn required')
class OrichalcumPulseTests(unittest.TestCase):
    def run_hook(self, ability, *, stat=False, category=0, sun=True, weather_enabled=True):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        at = 0x09D7F000
        cpu.mem_write(at, pulse._program(at, stat))
        cpu.mem_write(0x020243CC, struct.pack('<H', 0x20 if sun else 1))
        cpu.mem_write(0x03007D0C, struct.pack('<I', category))
        for register, value in ((ac.UC_ARM_REG_SP, 0x03007D00),
                                (ac.UC_ARM_REG_R0, 0x12345678),
                                (ac.UC_ARM_REG_R3, ability),
                                (ac.UC_ARM_REG_R6, 0xABCD)):
            cpu.reg_write(register, value)
        reached = []
        def stop(uc, address, _size, _data):
            if address == 0x09D45B54:
                uc.reg_write(ac.UC_ARM_REG_R0, int(weather_enabled))
                uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))
            elif address in (0x09D47C48, 0x09D4799A, 0x09D4799E,
                             0x09D5FB18, 0x09D5FB1C, 0x09D5F944, 0x09D5F946):
                reached.append(address)
                uc.emu_stop()
        cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
        cpu.emu_start(at | 1, 0, count=200)
        self.assertEqual(len(reached), 1)
        self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_SP), 0x03007D00)
        return reached[0], cpu.reg_read(ac.UC_ARM_REG_R6), cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_sun_entry_and_legacy_dispatch(self):
        self.assertEqual(self.run_hook(363), (0x09D47C48, 0xABCD, 0x12345678))
        for ability in (0, 70, 121, 122, 386):
            target, _, value = self.run_hook(ability)
            self.assertEqual(target, 0x09D4799A if ability == 121 else 0x09D4799E)
            self.assertEqual(value, 0x12345678)

    def test_sun_boost_is_physical_and_respects_weather(self):
        self.assertEqual(self.run_hook(363, stat=True)[:2], (0x09D5FB1C, 0x1555))
        for args in ({'sun': False}, {'weather_enabled': False}, {'category': 1}):
            self.assertEqual(self.run_hook(363, stat=True, **args)[0], 0x09D5FB18)
        for ability in (0, 67, 94, 363 - 1, 386):
            if ability == 363:
                continue
            target, _, value = self.run_hook(ability, stat=True)
            self.assertEqual(target, 0x09D5F944 if ability == 67 else 0x09D5F946)
            self.assertEqual(value, 0x12345678)

    @unittest.skipUnless(verified_rom_path() is not None, 'Verified local ROM required')
    def test_complete_native_stat_function(self):
        source = verified_rom_path().read_bytes()
        changed = bytearray(source)
        for index, hook in enumerate(pulse.HOOKS):
            at = 0x1D7F000 + index * 0x100
            data = pulse._program(0x08000000 + at, bool(index))
            changed[at:at + len(data)] = data
            changed[hook:hook + 4] = pulse._bl(hook, at)
        runner = test_native_gen9_moves.NativeFlowerTrickTests()
        runner.source, runner.modified = source, bytes(changed)
        for move, ability, sun, expected in ((1, 363, 0x20, 133), (1, 363, 0, 100),
                                             (52, 363, 0x20, 100), (1, 70, 0x20, 100),
                                             (52, 94, 0x20, 150)):
            cpu, write = runner.cpu()
            write(0x0203F000, ability, '<H')
            write(0x020243CC, sun, '<H')
            write(0x02024086, 100, '<H')
            write(0x0202408C, 100, '<H')
            write(0x0202409D, 6, '<B')
            write(0x020240A0, 6, '<B')
            for register, value in ((ac.UC_ARM_REG_R0, move), (ac.UC_ARM_REG_R1, 0),
                                    (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)):
                cpu.reg_write(register, value)
            runner.execute(cpu, 0x1D5F870)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), expected)

        for ability in (70, 363):
            cpu, write = runner.cpu()
            write(0x0203F008, ability, '<H')
            cpu.reg_write(ac.UC_ARM_REG_R7, 0)
            reached = []
            def stop(uc, address, _size, _data):
                if address == 0x09D47C5E:
                    reached.append(address)
                    uc.emu_stop()
            cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
            cpu.emu_start(0x09D47993, 0, count=1000)
            self.assertEqual(reached, [0x09D47C5E])
            self.assertEqual(struct.unpack('<H', cpu.mem_read(0x020243CC, 2))[0], 0x20)
