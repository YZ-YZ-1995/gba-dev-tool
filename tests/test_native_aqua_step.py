"""Pinned Aqua Step mapping and the native damage/speed execution path."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from gba_tool import gen9, native_gen9_moves
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Unicorn and verified ROM required")
class AquaStepTests(unittest.TestCase):
    def test_source_and_native_damage_speed_interactions(self):
        source = Path("references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = source.decode("utf-8")
        start = text.index("[MOVE_AQUA_STEP]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        for token in (".makesContact = TRUE", ".danceMove = TRUE", ".speed = 1",
                      ".self = TRUE", ".chance = 100"):
            self.assertIn(token, definition)
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY native execution fixture")
            report = gen9.apply(project, {"moves": ["aqua_step"]})
            self.assertTrue(native_gen9_moves.verify(project, 938, "aqua_step")["ok"])
            self.assertEqual(gen9.verify(project, report)["status"], "pass")
            rom = project.rom.data
            hit = run_damage_script(rom, 938)
            self.assertLess(hit["hp"][1], 200)
            self.assertEqual(hit["stages_user"][3], 7)
            sheer = run_damage_script(rom, 938, ability=125)
            self.assertTrue(sheer["sheer_force"])
            self.assertEqual(sheer["stages_user"][3], 6)
            for option in ("protected", "missed"):
                blocked = run_damage_script(rom, 938, **{option: True})
                self.assertEqual(blocked["hp"], [200, 200])
                self.assertEqual(blocked["stages_user"][3], 6)
            project.save()
            reopened = Project.open(directory)
            self.assertEqual(reopened.rom.data, rom)
            self.assertTrue(native_gen9_moves.verify(reopened, 938, "aqua_step")["ok"])

    def test_upgrade_of_exact_numeric_import_refuses_an_edited_move(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY numeric upgrade fixture")
            pack = gen9.load_pack()
            row = next(row for row in pack["moves"] if row["key"] == "aqua_step")
            row["reference_effect"] = "numeric_only_for_test"
            report = gen9.apply(project, {"moves": ["aqua_step"]}, pack=pack)
            name = report["entries"][0]["name"]
            self.assertEqual(report["entries"][0]["effect_status"], "numeric_only")
            project.adapter.update_record("moves", 938, {"power": 81})
            edited = project.rom.data
            with self.assertRaisesRegex(RomError, "differs from the unmodified"):
                native_gen9_moves.upgrade_numeric(project, 938, "aqua_step", name)
            self.assertEqual(project.rom.data, edited)
            project.rom.undo()
            before = project.rom.data
            native_gen9_moves.upgrade_numeric(project, 938, "aqua_step", name)
            self.assertEqual(project.adapter.get_record("moves", 938)["name"], name)
            self.assertTrue(native_gen9_moves.verify(project, 938, "aqua_step")["ok"])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertTrue(native_gen9_moves.verify(project, 938, "aqua_step")["ok"])


if __name__ == "__main__":
    unittest.main()
