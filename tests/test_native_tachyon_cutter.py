"""Verify Tachyon Cutter by executing the original ROM's battle routines."""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from gba_tool import gen9, native_gen9_moves as native, native_tachyon_cutter as move
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
import test_native_gen9_moves as aqua_tests
from test_native_twin_beam import run


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Unicorn and verified ROM required")
class TachyonCutterTests(unittest.TestCase):
    def test_pinned_reference(self):
        raw = Path("references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_TACHYON_CUTTER]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        for token in (".power = 50", ".type = TYPE_STEEL", ".accuracy = 0", ".pp = 10",
                      ".category = DAMAGE_CATEGORY_SPECIAL", ".strikeCount = 2", ".slicingMove = TRUE"):
            self.assertIn(token, definition)
        self.assertNotIn(".makesContact = TRUE", definition)

    def test_native_damage_accuracy_protection_and_sharpness(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY: native battle fixture")
            pack = gen9.load_pack()
            next(row for row in pack["moves"] if row["key"] == move.KEY)["name"] = "迅子利刃"
            row = next(row for row in pack["moves"] if row["key"] == move.KEY)
            self.assertIsNotNone(native.specification(row))
            changed = copy.deepcopy(row)
            changed["fields"]["accuracy"] = 100
            self.assertIsNone(native.specification(changed))
            entry = gen9.apply(project, {"moves": [move.KEY]}, pack=pack)["entries"][0]
            ident = entry["target_id"]
            self.assertTrue(native.verify(project, ident, move.KEY)["ok"])
            normal = run(project.rom.data, ident)
            self.assertEqual(len(normal["hits"]), 2)
            self.assertEqual(normal["checks"], 1)
            self.assertEqual(len(run(project.rom.data, ident, missed=True)["hits"]), 2)
            self.assertEqual(run(project.rom.data, ident, protected=True)["hits"], [])
            self.assertEqual(run(project.rom.data, ident, ability=181)["hits"], normal["hits"])
            self.assertEqual(run(project.rom.data, ident, attack=30)["hits"], normal["hits"])
            self.assertLess(run(project.rom.data, ident, special_attack=200)["hp"], normal["hp"])
            harness = aqua_tests.NativeAquaCutterTests()
            harness.source, harness.modified = project.rom.source, project.rom.data
            self.assertEqual(harness.ability_power(ident, ability=79, power=50), 75)
            self.assertEqual(harness.ability_power(ident, ability=79, power=50, suppressed=True), 50)


if __name__ == "__main__":
    unittest.main()
