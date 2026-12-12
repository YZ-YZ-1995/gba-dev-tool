"""Exercise both original Minimize consumers with the relocated move list."""

import tempfile
import unittest

from gba_tool import gen9
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Verified ROM and Unicorn required")
class MinimizeSlamTests(unittest.TestCase):
    def test_minimized_target_is_always_hit_for_double_damage(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY minimize fixture")
            move = gen9.apply(project, {"moves": ["supercell_slam"]})["entries"][0]["target_id"]
            old = list(project.native_move_traits.original["minimize"])
            project.native_move_traits.extend({"minimize": [move]})
            row = project.native_move_traits.layout["minimize"]
            self.assertEqual(row["members"], old + [move])
            for at in (0x1D489BC, 0x1D60430, 0x1D893C8):
                self.assertEqual(project.rom.pointer(at), row["offset"])
            normal = run_damage_script(project.rom.data, move)
            minimized = run_damage_script(project.rom.data, move, minimized=True)
            self.assertLessEqual(abs((200 - minimized["hp"][1]) - 2 * (200 - normal["hp"][1])), 2)
            self.assertEqual(run_damage_script(project.rom.data, move, missed=True)["hp"], [100, 200])
            self.assertLess(run_damage_script(project.rom.data, move, missed=True, minimized=True)["hp"][1], 200)
            self.assertEqual(run_damage_script(project.rom.data, move, protected=True, minimized=True)["hp"], [100, 200])
            self.assertEqual(project.native_move_traits.validate(), [])


if __name__ == "__main__":
    unittest.main()
