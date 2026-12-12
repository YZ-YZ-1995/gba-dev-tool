"""Run Axe Kick's reused crash path through the native interpreter."""

import tempfile
import unittest

from gba_tool import gen9, native_axe_kick
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), 'Verified ROM and Unicorn required')
class AxeKickTests(unittest.TestCase):
    def test_hit_miss_and_protect(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST ONLY native crash damage')
            for key in ('tera_blast', 'silk_trap', 'axe_kick'):
                gen9.apply(project, {'moves': [key]})
            project.native_move_traits.extend({'sheer_force': [939]})
            before = project.native_move_traits.layout['sheer_force']['members']
            self.assertEqual(native_axe_kick.install(project)['move'], 940)
            self.assertFalse(native_axe_kick.validate(project))
            self.assertEqual(set(project.native_move_traits.layout['sheer_force']['members']), set(before) | {940})
            hit = run_damage_script(project.rom.data, 940)
            self.assertEqual(hit['hp'][0], 200)
            self.assertLess(hit['hp'][1], 200)
            for option in ('missed', 'protected'):
                result = run_damage_script(project.rom.data, 940, **{option: True})
                self.assertEqual(result['hp'], [100, 200])
                self.assertEqual(result['status2_target'] & 7, 0)
            self.assertEqual(project.rom.read(project.move_addition.offset('stats') + 940 * 12 + 5, 1), b'\x1e')
            guaranteed = bytearray(project.rom.data)
            guaranteed[project.move_addition.offset('stats') + 940 * 12 + 5] = 100
            confusion = run_damage_script(guaranteed, 940, stop_after_secondary=False)
            self.assertNotEqual(confusion['status2_target'] & 7, 0)
            sheer = run_damage_script(guaranteed, 940, ability=125, stop_after_secondary=False)
            self.assertEqual(sheer['status2_target'] & 7, 0)
            self.assertTrue(sheer['sheer_force'])
            self.assertLess(sheer['hp'][1], confusion['hp'][1])
            project.rom.undo()
            self.assertEqual(project.native_move_traits.layout['sheer_force']['members'], before)
            self.assertFalse(native_axe_kick.validate(project))
            project.rom.redo()
            self.assertFalse(native_axe_kick.validate(project))
            self.assertEqual(set(project.native_move_traits.layout['sheer_force']['members']), set(before) | {940})


if __name__ == '__main__':
    unittest.main()
