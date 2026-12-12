"""Exercise the reused crash-on-miss script for Supercell Slam."""

from pathlib import Path
import tempfile
import unittest

from gba_tool import gen9, native_gen9_moves
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Verified ROM and Unicorn required")
class SupercellSlamTests(unittest.TestCase):
    def test_native_hit_miss_and_protect(self):
        source = Path("references/scarlet-violet/src_data_moves_info.h").read_text(encoding="utf8")
        definition = source.split("[MOVE_SUPERCELL_SLAM]", 1)[1].split("\n    [MOVE_", 1)[0]
        for value in ("EFFECT_RECOIL_IF_MISS", ".power = 100", ".accuracy = 95", ".makesContact = TRUE"):
            self.assertIn(value, definition)
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY native crash damage")
            row = gen9.apply(project, {"moves": ["supercell_slam"]})["entries"][0]
            move = row["target_id"]
            self.assertTrue(native_gen9_moves.verify(project, move, "supercell_slam")["ok"])
            hit = run_damage_script(project.rom.data, move)
            self.assertEqual(hit["hp"][0], 200)
            self.assertLess(hit["hp"][1], 200)
            for option in ("missed", "protected"):
                result = run_damage_script(project.rom.data, move, **{option: True})
                self.assertEqual(result["hp"], [100, 200])


if __name__ == "__main__":
    unittest.main()
