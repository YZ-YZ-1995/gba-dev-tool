"""Run Dragonize through the real conversion and damage routines."""
import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, dragonize
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
import test_native_gen9_moves as native

unicorn = native.unicorn

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(verified_rom_path() is not None, 'Verified local source ROM required')
class DragonizeTests(unittest.TestCase):
    def test_install_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', dragonize.ABILITY, {'name': '龙皮肤'})
            dragonize.authorize(project.rom)
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(dragonize, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    dragonize.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            dragonize.install(project)
            after = project.rom.data
            self.assertEqual(dragonize.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            with self.assertRaises(RomError):
                dragonize.install(project)

    @unittest.skipUnless(unicorn is not None, 'Optional Unicorn required')
    def test_conversion_boost_suppression_and_existing_abilities(self):
        source = verified_rom_path().read_bytes()
        modified = bytearray(source)
        near, far = 0x1F00000, 0x1000000
        modified[dragonize.HOOK:dragonize.HOOK + 4] = dragonize._bl(dragonize.HOOK, near)
        modified[near:near + dragonize.VENEER_SIZE] = dragonize.veneer(0x08000000 + far)
        modified[far:far + len(dragonize.entry())] = dragonize.entry()
        runner = native.NativeFlowerTrickTests()
        runner.source, runner.modified = source, bytes(modified)

        def conversion(move, ability, original=False, suppressed=False):
            cpu, write = runner.cpu(original)
            write(0x0203f000, ability, '<H')
            if suppressed:
                write(0x02030002, 0x40, '<B')
            for reg, value in ((ac.UC_ARM_REG_R0, 0), (ac.UC_ARM_REG_R1, move), (ac.UC_ARM_REG_R2, 1)):
                cpu.reg_write(reg, value)
            runner.execute(cpu, 0x1D5B5C0)
            return cpu.reg_read(ac.UC_ARM_REG_R0), cpu.mem_read(0x020300f5, 1)[0] & 0x10

        self.assertEqual(conversion(1, 382), (16, 0x10))
        self.assertEqual(conversion(1, 382, suppressed=True), (9, 0))
        for move in (45, 52, 237):
            self.assertEqual(conversion(move, 382), conversion(move, 0))
        for ability in (0, 79, 173, 174, 182, 184, 206, 229, 381, 383, 387):
            for move in (1, 45, 52, 237):
                self.assertEqual(conversion(move, ability), conversion(move, ability, original=True))

        def damage(ability):
            cpu, write = runner.cpu()
            write(0x0203f000, ability, '<H')
            for battler in (0, 1):
                base = 0x02024084 + battler * 88
                write(base, 25, '<H')
                for offset in (2, 4, 6, 8, 10):
                    write(base + offset, 100, '<H')
                cpu.mem_write(base + 0x18, b'\x06' * 8)
                write(base + 0x28, 200, '<H')
                write(base + 0x2a, 50, '<B')
                write(base + 0x2c, 200, '<H')
            for reg, value in ((ac.UC_ARM_REG_R0, 0), (ac.UC_ARM_REG_R1, 1), (ac.UC_ARM_REG_R2, 1)):
                cpu.reg_write(reg, value)
            runner.execute(cpu, 0x1D5B5C0)
            move_type = cpu.reg_read(ac.UC_ARM_REG_R0)
            write(0x03007d00, 40)
            write(0x03007d04, 0)
            for reg, value in ((ac.UC_ARM_REG_R0, 1), (ac.UC_ARM_REG_R1, move_type),
                               (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1), (ac.UC_ARM_REG_LR, 0x03007ff1)):
                cpu.reg_write(reg, value)
            cpu.emu_start(0x09D5FF0D, 0x03007ff0, count=100000)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), 0x03007ff0)
            return struct.unpack('<I', cpu.mem_read(0x020241F0, 4))[0]

        self.assertEqual((damage(0), damage(174), damage(382)), (11, 13, 13))


if __name__ == '__main__':
    unittest.main()
