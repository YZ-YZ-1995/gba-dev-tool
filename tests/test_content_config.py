"""Integration tests for the unified content blueprint on a disposable ROM project."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from gba_tool import content_config as cc
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import ULTIMATE_SHA256
from gba_tool.cli import execute, parser
from gba_tool.project import Project
from gba_tool.rom import RomError

ROOT = Path(__file__).resolve().parents[1]
ARENA = (0x1F80000, 0x2000000)
ARENA_EVIDENCE = "TEST-ONLY arena fixture; FF bytes are not gameplay evidence"

MINIMAL = {
    "format": "gba-content-blueprint-1",
    "move": {"template": 1, "name": "测试招式", "power": 55},
    "item": {"template": 181, "name": "训练装置"},
    "ability": {"name": "土食", "effect": "earth_eater"},
    "species": {"name": "测试新种", "stats": [40, 61, 54, 65, 45, 45], "types": [12, 12],
                "abilities": [342, 342, 342], "level_up": [{"move": 938, "level": 1}],
                "evolutions": [], "egg_moves": []},
}


class ContentWorkflowTests(unittest.TestCase):
    def test_plan_preserves_installed_absorb_type_when_editing_text(self):
        manager = Mock(active=True, active_absorb_type=11)
        project = Mock(ability_addition=manager)
        counts = {"moves": 0, "items": 0, "abilities": 1, "species": 0}
        with patch("gba_tool.capacity.current_counts", return_value=counts):
            self.assertEqual(cc.plan(project, {"ability": {"name": "吸水测试"}})["status"], "ready")
            self.assertEqual(cc.plan(project, {"ability": {"name": "吸水测试", "absorb_type": 11}})["status"], "ready")
            blocked = cc.plan(project, {"ability": {"name": "吸水测试", "absorb_type": 4}})
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("compiled into the installed native hook", blocked["errors"][0])

    def test_verify_detects_changes_in_global_teaching_slots(self):
        blueprint = {"species": {"tm_moves": {"0": 10}, "tutor_moves": {"0": 20}}}
        base_data = b"synthetic base"
        project = Mock(directory=Path("synthetic"), validate=Mock(return_value=[]))
        project.rom.data = base_data
        project.rom.sha256 = hashlib.sha256(base_data).hexdigest()
        project.move_addition.active = project.item_addition.active = project.ability_addition.active = False
        project.species_addition.active = True
        project.species_addition.new_id_count = 1
        project.adapter.species_count = 1201
        project.adapter.egg_offset = 0
        project.adapter.species_offset.return_value = 0
        records = {"species": {**dict.fromkeys(cc.SPECIES_DIRECT), "items": [], "abilities": []},
                   "evolutions": {"evolutions": []}, "level_up": {"moves": []}, "egg": {"moves": []},
                   "tm": {"compatible": []}, "tutor": {"compatible": []},
                   "tm_moves": {"move": 11}, "tutor_moves": {"move": 21}}
        project.adapter.get_record.side_effect = lambda table, _: records[table]
        with patch.object(Path, "read_bytes", return_value=base_data):
            checked = cc.verify(project, blueprint)
            self.assertEqual(checked["status"], "fail")
            self.assertEqual([c["name"] for c in checked["checks"] if c["status"] == "fail"],
                             ["tm_moves[0]", "tutor_moves[0]"])
            records["tm_moves"]["move"] = 10
            records["tutor_moves"]["move"] = 20
            self.assertEqual(cc.verify(project, blueprint)["status"], "pass")
            with self.assertRaisesRegex(RomError, "species.tm_moves"):
                cc.verify(project, {"species": {"tm_moves": []}})


@unittest.skipUnless(verified_rom_path() is not None, "verified local ROM unavailable")
class ContentConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="gba-content-")
        self.directory = Path(self.temporary.name) / "project"
        self.project = Project.create(self.source, self.directory)
        self.project.approve_free(*ARENA, ARENA_EVIDENCE)
        self.project.save()

    def tearDown(self):
        self.temporary.cleanup()

    def test_plan_blocks_invented_ids_effects_and_unverified_acquisition(self):
        cases = [
            {**MINIMAL, "move": {**MINIMAL["move"], "template": 99999}},
            {**MINIMAL, "move": {**MINIMAL["move"], "effect": 200}},
            {**MINIMAL, "ability": {**MINIMAL["ability"], "effect": "weather"}},
            {**MINIMAL, "item": {**MINIMAL["item"], "template": 13}},
            {**MINIMAL, "item": {**MINIMAL["item"], "acquisition": {"shop_inventory": [1]}}},
            {**MINIMAL, "species": {**MINIMAL["species"], "abilities": [999, 999, 999]}},
            {**MINIMAL, "species": {**MINIMAL["species"], "level_up": [{"move": 9999, "level": 1}]}},
            {**MINIMAL, "species": {**MINIMAL["species"], "egg_moves": list(range(1, 18))}},
        ]
        for blueprint in cases:
            with self.subTest(blueprint=blueprint):
                result = cc.plan(self.project, blueprint)
                self.assertEqual(result["status"], "blocked")
                self.assertTrue(result["errors"])
                with self.assertRaises(RomError):
                    cc.apply(self.project, blueprint)
        self.assertEqual(bytes(self.project.rom.data), self.project.rom.source)
        self.assertEqual(self.project.rom.history, [])

    def test_full_blueprint_applies_verifies_and_undoes_as_one_transaction(self):
        result = cc.apply(self.project, MINIMAL)
        self.assertEqual(result["validation_errors"], 0)
        self.assertEqual(len(self.project.rom.history), 1)
        self.assertEqual(self.project.adapter.get_record("species", 1200)["stats"], [40, 61, 54, 65, 45, 45])
        self.assertEqual(self.project.adapter.get_record("moves", 938)["power"], 55)
        checked = cc.verify(self.project, MINIMAL)
        self.assertEqual(checked["status"], "pass", [c for c in checked["checks"] if c["status"] == "fail"])
        self.assertEqual(checked["summary"]["failed"], 0)
        self.project.rom.undo()
        self.assertEqual(bytes(self.project.rom.data), self.project.rom.source)
        self.assertEqual(self.project.rom.allocations, [])

    def test_alternative_native_effect_template_and_configured_trigger_type(self):
        blueprint = json.loads(json.dumps(MINIMAL, ensure_ascii=False))
        blueprint["move"] = {"template": 2, "name": "复用原生效果"}
        blueprint["ability"] = {"name": "吸水测试", "effect": "earth_eater", "absorb_type": 11,
                                "description": "受到水属性招式时免疫并回复。"}
        cc.apply(self.project, blueprint)
        self.assertEqual(self.project.move_addition.template_id, 2)
        self.assertEqual(self.project.ability_addition.active_absorb_type, 11)
        self.assertEqual(self.project.move_addition.validate(), [])
        self.assertEqual(self.project.ability_addition.validate(), [])
        self.assertEqual([i for i in self.project.validate() if i["severity"] == "error"], [])
        checked = cc.verify(self.project, blueprint)
        self.assertEqual(checked["status"], "pass", [c for c in checked["checks"] if c["status"] == "fail"])
        self.project.rom.undo()
        self.assertEqual(bytes(self.project.rom.data), self.project.rom.source)

    def test_verify_without_blueprint_is_a_read_only_structure_check(self):
        cc.apply(self.project, MINIMAL)
        before = bytes(self.project.rom.data)
        checked = cc.verify(self.project)
        self.assertEqual(checked["status"], "pass")
        self.assertGreater(checked["summary"]["skipped"], 0)
        self.assertEqual(checked["summary"]["failed"], 0)
        self.assertEqual(bytes(self.project.rom.data), before)

    def test_cli_catalog_plan_and_verify_are_consistent(self):
        catalog = execute(parser().parse_args(["content-catalog", str(self.directory)]))
        self.assertEqual(catalog["native_effect_count"], 215)
        self.assertEqual(catalog["identifiable_effect_templates"], 835)
        self.assertFalse(catalog["acquisition_paths"]["shop_inventory"])
        template = execute(parser().parse_args(["content-catalog", str(self.directory), "--template", "163"]))
        self.assertEqual(template["template_id"], 163)
        self.assertEqual(template["power"], 70)
        planned = execute(parser().parse_args(["content-plan", str(self.directory), "--data", json.dumps(MINIMAL)]))
        self.assertEqual(planned["status"], "ready")
        report = Path(self.temporary.name) / "verify.json"
        checked = execute(parser().parse_args(["content-apply", str(self.directory), "--data", json.dumps(MINIMAL)]))
        self.assertEqual(checked["validation_errors"], 0)
        summary = execute(parser().parse_args(["content-verify", str(self.directory), "--output", str(report)]))
        self.assertEqual(summary["status"], "pass")
        self.assertTrue(report.exists())
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["status"], "pass")


if __name__ == "__main__":
    unittest.main()
