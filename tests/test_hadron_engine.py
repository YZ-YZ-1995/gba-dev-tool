"""Focused native entry and stat checks, including the existing ability path."""
import struct
import unittest

from gba_tool import hadron_engine as hadron, orichalcum_pulse as pulse
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
import test_native_gen9_moves

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Native ROM and Unicorn required')
class HadronEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = verified_rom_path().read_bytes()
        changed = bytearray(source)
        for index, hook in enumerate(pulse.HOOKS):
            old, extension = 0x1D7F000 + index * 0x100, 0x1D7F200 + index * 0x100
            body = bytearray(pulse._program(0x08000000 + old, bool(index)))
            body[:4] = pulse._bl(old, extension)
            changed[old:old + len(body)] = body
            data = hadron.code(0x08000000 + extension, 0x08000000 + old, bool(index))
            changed[extension:extension + len(data)] = data
            changed[hook:hook + 4] = pulse._bl(hook, old)
        cls.runner = test_native_gen9_moves.NativeFlowerTrickTests()
        cls.runner.source, cls.runner.modified = source, bytes(changed)

    def test_electric_surge_and_sun_entry(self):
        for ability, destination in ((364, 0x09D48040), (164, 0x09D48040), (363, 0x09D47C48)):
            cpu, write = self.runner.cpu()
            write(0x0203F008, ability, '<H')
            cpu.reg_write(ac.UC_ARM_REG_R7, 0)
            reached = []
            def stop(uc, address, _size, _data):
                if address == destination:
                    reached.append(address)
                    uc.emu_stop()
            cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
            cpu.emu_start(0x09D47993, 0, count=1000)
            self.assertEqual(reached, [destination])

        for ability in (164, 364):
            cpu, write = self.runner.cpu()
            write(0x0203F008, ability, '<H')
            cpu.reg_write(ac.UC_ARM_REG_R7, 0)
            reached = []
            def stop(uc, address, _size, _data):
                if address == 0x09D48540:
                    reached.append(address)
                    uc.emu_stop()
            cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
            cpu.emu_start(0x09D47993, 0, count=5000)
            self.assertEqual(reached, [0x09D48540])
            self.assertEqual(struct.unpack('<I', cpu.mem_read(0x020300D4, 4))[0] & 0x1E000, 0xA000)

    def test_special_attack_depends_on_electric_terrain(self):
        cases = ((52, 364, 0xA000, 133), (52, 364, 0, 100), (52, 364, 0xA00, 100),
                 (1, 364, 0xA000, 100), (52, 164, 0xA000, 100),
                 (1, 363, 0, 133))
        for move, ability, field, expected in cases:
            cpu, write = self.runner.cpu()
            write(0x0203F000, ability, '<H')
            write(0x020300D4, field)
            write(0x020243CC, 0x20, '<H')
            write(0x02024086, 100, '<H')
            write(0x0202408C, 100, '<H')
            write(0x0202409D, 6, '<B')
            write(0x020240A0, 6, '<B')
            for reg, value in ((ac.UC_ARM_REG_R0, move), (ac.UC_ARM_REG_R1, 0),
                               (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)):
                cpu.reg_write(reg, value)
            self.runner.execute(cpu, 0x1D5F870)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), expected)

        cpu, write = self.runner.cpu()
        write(0x0203F000, 364, '<H')
        write(0x020300D4, 0xA000)
        write(0x02030002, 0x40, '<B')
        for at in (0x02024086, 0x0202408C):
            write(at, 100, '<H')
        for at in (0x0202409D, 0x020240A0):
            write(at, 6, '<B')
        for reg, value in ((ac.UC_ARM_REG_R0, 52), (ac.UC_ARM_REG_R1, 0),
                           (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)):
            cpu.reg_write(reg, value)
        self.runner.execute(cpu, 0x1D5F870)
        self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), 100)
