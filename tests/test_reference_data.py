import copy
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import ULTIMATE_SHA256
from gba_tool.reference_data import load_reference_pack, validate_reference_pack, prepare_reference, import_reference
from gba_tool.rom import RomError, RomImage
from gba_tool.project import Project


class ReferenceDataTests(unittest.TestCase):
    def test_real_reference_imports_keep_verified_rules_and_no_inherited_evolution(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        with TemporaryDirectory() as temporary:
            p = Project.create(source, Path(temporary) / "test-only")
            p.approve_free(0x1F80000, 0x2000000,
                           "TEST-ONLY reference integration fixture; no gameplay space ownership claim")
            species = import_reference(p, "species", "sprigatito")
            move = import_reference(p, "moves", "aqua_cutter")
            ability = import_reference(p, "abilities", "earth_eater")
            self.assertEqual((species["id"], move["id"], ability["id"]), (1200, 938, 342))
            self.assertEqual(species["stats"], [40, 61, 54, 65, 45, 45])
            self.assertEqual(species["abilities"], [65, 65, 80])
            self.assertTrue(all(not row["method"] for row in p.adapter.get_record("evolutions", 1200)["evolutions"]))
            self.assertEqual(p.adapter.get_record("level_up", 1200)["moves"], [])
            self.assertFalse(any(p.adapter.get_record("tm", 1200)["compatible"]))
            self.assertFalse(any(p.adapter.get_record("tutor", 1200)["compatible"]))
            self.assertEqual((move["power"], move["type"], move["flags"], move["category"]), (70, 11, 0x72, 0))
            self.assertEqual(p.move_addition.template_id, 163)
            self.assertEqual([issue for issue in p.validate() if issue["severity"] == "error"], [])
            self.assertEqual(len(p.rom.history), 3)
            expected = p.rom.data
            p.save()
            reopened = Project.open(p.directory)
            self.assertEqual(reopened.rom.data, expected)
            self.assertEqual(reopened.move_addition.template_id, 163)
            for _ in range(3):
                reopened.rom.undo()
            self.assertEqual(reopened.rom.data, reopened.rom.source)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), ULTIMATE_SHA256)

    def adapter(self, species=None):
        records = {"species": [] if species is None else species, "moves": [],
                   "abilities": [{"id": 65, "name": "茂盛"}, {"id": 80, "name": "变幻自如"},
                                 {"id": 79, "name": "锋锐"}]}
        return SimpleNamespace(id="ultimate-emerald-55", rom=SimpleNamespace(sha256=ULTIMATE_SHA256),
                               records=lambda table: records[table])

    def test_offline_pack_has_source_pin_and_exact_stat_order(self):
        pack = load_reference_pack()
        self.assertEqual(validate_reference_pack(pack), [])
        self.assertEqual(pack["source"]["commit"], "201cbf9668b92cf66eabff8ba31aeef5314f6a1a")
        self.assertEqual(pack["species"][0]["fields"]["stats"], [40, 61, 54, 65, 45, 45])
        self.assertEqual(pack["moves"][0]["fields"], {"power": 70, "accuracy": 100, "pp": 20, "priority": 0})

    def test_species_resolves_local_types_abilities_and_calls_actual_addition(self):
        adapter = self.adapter()
        adapter.update_record = Mock()
        adapter.get_record = Mock(return_value={"id": 1200, "name": "新叶喵"})
        project = SimpleNamespace(adapter=adapter, add_species=Mock(return_value={"id": 1200}),
                                  rom=RomImage(bytes(192)), validate=lambda: [])
        plan = prepare_reference(project.adapter, "species", "sprigatito")
        self.assertEqual(plan["national_dex_reference"], 906)
        self.assertNotIn("id", plan["fields"])
        self.assertEqual(plan["fields"]["types"], [12, 12])
        self.assertEqual(plan["fields"]["abilities"], [65, 65, 80])
        self.assertEqual(import_reference(project, "species", "sprigatito"), {"id": 1200, "name": "新叶喵"})
        project.add_species.assert_called_once_with(plan["fields"])
        self.assertEqual(adapter.update_record.call_args_list[0].args, ("evolutions", 1200, {"evolutions": []}))
        self.assertEqual(adapter.update_record.call_args_list[1].args, ("level_up", 1200, {"moves": []}))
        self.assertEqual(adapter.update_record.call_args_list[2].args, ("tm", 1200, {"compatible": [False] * 128}))
        self.assertEqual(adapter.update_record.call_args_list[3].args, ("tutor", 1200, {"compatible": [False] * 127}))

    def test_reference_species_creation_and_association_cleanup_share_one_real_transaction(self):
        rom = RomImage(b"\xff" * 512)
        rom.authorize(192, 200, "synthetic reference transaction fixture")
        adapter = self.adapter()
        def add_species(fields):
            with rom.transaction("nested addition"):
                rom.write(192, b"A")
            return {"id": 1200}
        def update(table, index, fields):
            rom.write(193 + ["evolutions", "level_up", "tm", "tutor"].index(table), b"B")
        adapter.update_record = update
        adapter.get_record = lambda table, index: {"id": index}
        project = SimpleNamespace(adapter=adapter, rom=rom, add_species=add_species, validate=lambda: [])
        import_reference(project, "species", "sprigatito")
        self.assertEqual(len(rom.history), 1)
        self.assertEqual(rom.read(192, 5), b"ABBBB")
        rom.undo()
        self.assertEqual(rom.data, rom.source)
        def fail_cleanup(table, index, fields):
            update(table, index, fields)
            if table == "level_up":
                raise RomError("synthetic allocation failure")
        adapter.update_record = fail_cleanup
        with self.assertRaisesRegex(RomError, "allocation failure"):
            import_reference(project, "species", "sprigatito")
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.history, [])

    def test_existing_gen9_ability_is_selected_by_name_instead_of_source_number(self):
        plan = prepare_reference(self.adapter(), "abilities", "sharpness")
        self.assertEqual(plan["existing_ids"], [79])
        self.assertTrue(plan["can_import"])
        self.assertFalse(plan["needs_native"])
        project = SimpleNamespace(adapter=self.adapter(), add_ability=Mock())
        self.assertEqual(import_reference(project, "abilities", "sharpness"), 79)
        project.add_ability.assert_not_called()

    def test_earth_eater_calls_supported_native_effect_and_ignores_source_enum(self):
        project = SimpleNamespace(adapter=self.adapter(), add_ability=Mock(return_value=342))
        plan = prepare_reference(project.adapter, "abilities", "earth_eater")
        self.assertEqual(plan["action"], "add_ability")
        self.assertFalse(plan["needs_native"])
        self.assertEqual(plan["fields"]["effect"], "earth_eater")
        self.assertEqual(import_reference(project, "abilities", "earth_eater"), 342)
        project.add_ability.assert_called_once_with(plan["fields"])

    def test_unsupported_mechanics_cannot_be_certified_by_untrusted_json(self):
        pack = load_reference_pack()
        pack["moves"][0]["key"] = "unreviewed_move"
        pack["moves"][0]["source_symbol"] = "MOVE_UNREVIEWED"
        pack["moves"][0]["needs_native"] = False
        pack["moves"][0]["effect_mapping"]["supported"] = True
        project = SimpleNamespace(adapter=self.adapter(), add_species=Mock(), add_move=Mock())
        with self.assertRaisesRegex(RomError, "native behavior"):
            import_reference(project, "moves", "unreviewed_move", pack)
        with self.assertRaisesRegex(RomError, "native behavior"):
            import_reference(project, "abilities", "purifying_salt", pack)
        project.add_move.assert_not_called()
        project.add_species.assert_not_called()

    def test_aqua_cutter_import_uses_reviewed_slash_and_sharpness_mapping(self):
        project = SimpleNamespace(adapter=self.adapter(), add_move=Mock(return_value=938))
        plan = prepare_reference(project.adapter, "moves", "aqua_cutter")
        self.assertTrue(plan["can_import"])
        self.assertFalse(plan["needs_native"])
        self.assertEqual(plan["template_id"], 163)
        self.assertEqual(plan["fields"]["flags"], 0x72)
        self.assertEqual(plan["fields"]["type"], 11)
        self.assertEqual(import_reference(project, "moves", "aqua_cutter"), 938)
        project.add_move.assert_called_once_with(163, plan["fields"])

    def test_existing_species_and_missing_ability_fail_before_any_mutation(self):
        project = SimpleNamespace(adapter=self.adapter([{"id": 1200, "name": "新叶喵"}]), add_species=Mock())
        with self.assertRaisesRegex(RomError, "already exists"):
            import_reference(project, "species", "sprigatito")
        pack = load_reference_pack()
        pack["species"][0]["ability_names"][0] = "不存在的特性"
        with self.assertRaisesRegex(RomError, "absent or ambiguous"):
            prepare_reference(self.adapter(), "species", "sprigatito", pack)
        project.add_species.assert_not_called()

    def test_bad_reference_fields_duplicates_and_json_are_rejected(self):
        pack = load_reference_pack()
        for mutate in (lambda p: p["source"].update(commit="master"),
                       lambda p: p["species"].append(copy.deepcopy(p["species"][0])),
                       lambda p: p["species"][0]["fields"]["stats"].__setitem__(0, True),
                       lambda p: p["species"][0]["fields"].update(rom_offset=10),
                       lambda p: p["species"][0]["fields"].update(growth=6)):
            changed = copy.deepcopy(pack)
            mutate(changed)
            with self.assertRaises(RomError):
                validate_reference_pack(changed)
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "reference.json"
            path.write_text("{bad json", encoding="utf-8")
            with self.assertRaises(RomError):
                load_reference_pack(path)
            path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(load_reference_pack(path), pack)

    def test_packed_facts_match_pinned_source_text(self):
        root = Path(__file__).resolve().parents[1] / "references" / "scarlet-violet"
        if not root.exists():
            self.skipTest("Source evidence snapshot unavailable")
        species = (root / "src_data_pokemon_species_info_gen_9_families.h").read_text(encoding="utf-8")
        block = species[species.index("[SPECIES_SPRIGATITO]"):species.index("[SPECIES_FLORAGATO]")]
        stats = [int(re.search(r"\." + key + r"\s*=\s*(\d+)", block)[1]) for key in
                 ("baseHP", "baseAttack", "baseDefense", "baseSpeed", "baseSpAttack", "baseSpDefense")]
        self.assertEqual(stats, load_reference_pack()["species"][0]["fields"]["stats"])
        moves = (root / "src_data_moves_info.h").read_text(encoding="utf-8")
        block = moves[moves.index("[MOVE_AQUA_CUTTER]"):moves.index("[MOVE_BLAZING_TORQUE]")]
        for key, value in load_reference_pack()["moves"][0]["fields"].items():
            self.assertEqual(int(re.search(r"\." + key + r"\s*=\s*(\d+)", block)[1]), value)
        self.assertIn(".criticalHitStage", block)
        self.assertIn(".slicingMove = TRUE", block)


if __name__ == "__main__":
    unittest.main()
