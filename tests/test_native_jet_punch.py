"""Validate Jet Punch against the pinned source and actual native power code."""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9, native_gen9_moves as native, native_jet_punch as jet
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script
import test_native_gen9_moves as existing_tests

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class JetPunchTests(unittest.TestCase):
    def test_pinned_reference_and_strict_numeric_match(self):
        raw = (ROOT / "references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_JET_PUNCH]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        for fragment in (".priority = 1", ".makesContact = TRUE", ".punchingMove = TRUE",
                         ".metronomeBanned = TRUE"):
            self.assertIn(fragment, definition)
        row = next(row for row in gen9.load_pack()["moves"] if row["key"] == jet.KEY)
        spec = native.specification(row)
        self.assertIsNotNone(spec)
        self.assertTrue(any("挥指" in item for item in spec["effect_limitations"]))
        changed = copy.deepcopy(row)
        changed["fields"]["priority"] = 0
        self.assertIsNone(native.specification(changed))

    def test_upgrade_existing_numeric_row_and_native_iron_fist(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY fixture, not production free space")
            with patch.object(native, "specification", return_value=None):
                report = gen9.apply(project, {"moves": [jet.KEY]})
            row = report["entries"][0]
            self.assertEqual(row["effect_status"], "numeric_only")
            old_punches = project.native_move_traits.layout["punching"]["members"]
            native.upgrade_numeric(project, row["target_id"], jet.KEY, row["name"])
            self.assertTrue(native.verify(project, row["target_id"], jet.KEY)["ok"])
            self.assertEqual(project.native_move_traits.layout["punching"]["members"],
                             old_punches + [row["target_id"]])
            self.assertEqual(project.adapter.get_record("moves", row["target_id"])["priority"], 1)
            self.assertEqual([x for x in project.validate() if x["severity"] == "error"], [])
            project.save()
            reopened = Project.open(directory)
            self.assertTrue(native.verify(reopened, row["target_id"], jet.KEY)["ok"])
            if existing_tests.unicorn is not None:
                harness = existing_tests.NativeAquaCutterTests()
                harness.source, harness.modified = project.rom.source, reopened.rom.data
                self.assertEqual(harness.ability_power(row["target_id"], ability=89, power=60), 72)
                self.assertEqual(harness.ability_power(row["target_id"], ability=89, power=60, suppressed=True), 60)
                self.assertEqual(harness.ability_power(row["target_id"], ability=0, power=60), 60)
                self.assertEqual(harness.ability_power(row["target_id"], ability=79, power=60), 60)
                hit = run_damage_script(reopened.rom.data, row["target_id"])
                blocked = run_damage_script(reopened.rom.data, row["target_id"], protected=True)
                missed = run_damage_script(reopened.rom.data, row["target_id"], missed=True)
                self.assertLess(hit["hp"][1], 200)
                self.assertEqual(blocked["hp"], [200, 200])
                self.assertEqual(missed["hp"], [200, 200])


if __name__ == "__main__":
    unittest.main()
