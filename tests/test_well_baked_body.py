import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, well_baked_body as module
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from test_ability_addition import NativeEarthEaterTests, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class WellBakedBodyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        NativeEarthEaterTests.setUpClass()
        cls.harness = NativeEarthEaterTests('test_earth_eater_native_heal_full_hp_block_and_minimum')
        data = bytearray(cls.harness.modified)
        near, far = 0x1F00700, 0x1001000
        code = module.entry(0x08000000 + far)
        data[far:far + len(code)] = code
        data[near:near + module.VENEER_SIZE] = module.veneer(0x08000000 + far)
        data[module.HOOK:module.HOOK + 4] = module._bl(module.HOOK, near)
        cls.harness.modified = bytes(data)

    def test_fire_immunity_defense_boost_and_original_abilities(self):
        # The native stat routine receives 0x22 (Defense +2), then queues its battle script.
        calls = []
        factory = unicorn.Uc
        def cpu(*args):
            result = factory(*args)
            def hook(uc, address, _size, _context):
                if address == 0x09D4521C:
                    calls.append(uc.reg_read(unicorn.arm_const.UC_ARM_REG_R2))
            result.hook_add(unicorn.UC_HOOK_CODE, hook)
            return result
        with patch.object(unicorn, 'Uc', cpu):
            result = self.harness.run_native(ability=348, move_type=10)
        self.assertEqual((result['effect'], result['recorded_ability']), (1, 348))
        self.assertEqual(calls, [0x22])
        self.assertNotEqual(result['script'], 0)
        self.assertEqual(self.harness.run_native(ability=348, move_type=11)['effect'], 0)
        for options in ({'move': 0}, {'self_hit': True}, {'attacker_ability': 104},
                        {'attacker_ability': 335}, {'attacker_ability': 341}):
            self.assertEqual(self.harness.run_native(ability=348, move_type=10, **options)['effect'], 0)
        for ability in (0, 10, 11, 26, 87, 153, 157, 341):
            for move_type in (10, 11, 12):
                self.assertEqual(self.harness.run_native(ability=ability, move_type=move_type),
                                 self.harness.run_native(ability=ability, move_type=move_type, original=True),
                                 (ability, move_type))

    def test_install_rollback_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY arena')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 348, {'name': '焦香之躯'})
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(module, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    module.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            module.install(project)
            after = project.rom.data
            self.assertEqual(module.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)


if __name__ == '__main__':
    unittest.main()

