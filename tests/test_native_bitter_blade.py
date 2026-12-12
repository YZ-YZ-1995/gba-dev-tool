"""Check Bitter Blade against the pinned source and real native battle code."""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9, native_gen9_moves as native, native_bitter_blade as blade
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn
import test_native_gen9_moves as existing_tests

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class BitterBladeTests(unittest.TestCase):
    def test_pinned_source_and_mapping(self):
        raw = (ROOT / "references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_BITTER_BLADE]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        for fragment in (".slicingMove = TRUE", ".makesContact = TRUE", ".healingMove = TRUE",
                         ".moveEffect = MOVE_EFFECT_ABSORB", ".argument.absorbPercentage = 50"):
            self.assertIn(fragment, definition)
        row = next(x for x in gen9.load_pack()["moves"] if x["key"] == blade.KEY)
        spec = native.specification(row)
        self.assertIsNotNone(spec)
        self.assertTrue(any("回复封锁" in item for item in spec["effect_limitations"]))
        changed = copy.deepcopy(row)
        changed["fields"]["power"] = 80
        self.assertIsNone(native.specification(changed))

    @unittest.skipUnless(unicorn is not None, "Optional Unicorn required for native execution")
    def test_numeric_upgrade_and_real_damage_healing_and_sharpness(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY fixture, not production free space")
            with patch.object(native, "specification", return_value=None):
                row = gen9.apply(project, {"moves": [blade.KEY]})["entries"][0]
            self.assertEqual(row["effect_status"], "numeric_only")
            native.upgrade_numeric(project, row["target_id"], blade.KEY, row["name"])
            self.assertTrue(native.verify(project, row["target_id"], blade.KEY)["ok"])
            move = row["target_id"]
            hit = run_damage_script(project.rom.data, move, user_hp=50)
            self.assertLess(hit["hp"][1], 200)
            self.assertEqual(hit["hp"][0], 50 + (200 - hit["hp"][1]) // 2)
            blocked = run_damage_script(project.rom.data, move, user_hp=50, protected=True)
            self.assertEqual(blocked["hp"], [50, 200])
            harness = existing_tests.NativeAquaCutterTests()
            harness.source, harness.modified = project.rom.source, project.rom.data
            self.assertEqual(harness.ability_power(move, ability=79, power=90), 135)
            self.assertEqual(harness.ability_power(move, ability=79, power=90, suppressed=True), 90)


if __name__ == "__main__":
    unittest.main()
