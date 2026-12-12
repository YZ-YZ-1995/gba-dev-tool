"""Confirm pinned classifications and execute the original native trait routine."""
import struct
import tempfile
import unittest

from gba_tool import champions_missing_move_traits as changes
from gba_tool.native_move_traits import MEMBERSHIP_HELPER, TABLES
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), 'Unicorn and verified ROM required')
class ChampionsMissingTraits(unittest.TestCase):
    def test_install_preserves_original_and_native_membership(self):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR
        with tempfile.TemporaryDirectory() as directory:
            p = Project.create(verified_rom_path(), directory)
            p.approve_free(0x1F80000, 0x2000000, 'TEST ONLY: move traits')
            before = p.native_move_traits.layout
            after = changes.install(p)
            self.assertEqual(p.native_move_traits.validate(), [])
            import test_native_gen9_moves as native
            harness = native.NativeAquaCutterTests()
            harness.source, harness.modified = p.rom.source, p.rom.data
            for move, _, _ in changes.ROWS['punching']:
                self.assertEqual(harness.ability_power(move, ability=89, power=100), 120)
                self.assertEqual(harness.ability_power(move, ability=89, power=100, suppressed=True), 100)
                self.assertEqual(harness.ability_power(move, ability=0, power=100), 100)
            for kind, rows in changes.ROWS.items():
                self.assertEqual(after[kind]['members'], before[kind]['members'] + [r[0] for r in rows])
                u = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
                u.mem_map(0x08000000, 0x2000000)
                u.mem_write(0x08000000, p.rom.data)
                u.reg_write(UC_ARM_REG_LR, 0x08000001)
                for move in (r[0] for r in rows):
                    u.reg_write(UC_ARM_REG_R0, move)
                    u.reg_write(UC_ARM_REG_R1, 0x08000000 + after[kind]['offset'])
                    u.emu_start((0x08000000 + MEMBERSHIP_HELPER) | 1, 0x08000000, count=2000)
                    self.assertEqual(u.reg_read(UC_ARM_REG_R0), 1)
                u.reg_write(UC_ARM_REG_R0, 1)
                u.reg_write(UC_ARM_REG_R1, 0x08000000 + after[kind]['offset'])
                u.emu_start((0x08000000 + MEMBERSHIP_HELPER) | 1, 0x08000000, count=2000)
                self.assertEqual(u.reg_read(UC_ARM_REG_R0), int(1 in after[kind]['members']))


if __name__ == '__main__':
    unittest.main()
