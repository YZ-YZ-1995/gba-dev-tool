"""Ninth-generation content: pack integrity, planning and verified import."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from gba_tool import capacity, gen9
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path

ARENA = (0x1F80000, 0x2000000)
EVIDENCE = "TEST-ONLY arena fixture for content import; FF bytes do not prove gameplay safety"
ROM = verified_rom_path()


def require_rom(test):
    if ROM is None:
        test.skipTest("verified ROM is not available")


def project_in(directory):
    project = Project.create(ROM, directory)
    project.approve_free(*ARENA, EVIDENCE)
    return project


class VerificationTests(unittest.TestCase):
    def test_detects_changed_added_fields_beyond_the_name(self):
        record = {"name": "土食", "description": "wrong", "price": 20}
        project = SimpleNamespace(adapter=SimpleNamespace(get_record=lambda kind, target: record))
        report = {"entries": [{"kind": "abilities", "key": "earth_eater", "target_id": 342,
                               "action": "add", "name": "土食",
                               "fields": {"name": "土食", "description": "expected", "price": 20}}]}
        result = gen9.verify(project, report)
        self.assertEqual(result["status"], "fail")
        self.assertEqual([row["check"] for row in result["checks"] if row["status"] == "fail"],
                         ["abilities/earth_eater description"])


class PackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = gen9.load_pack()

    def test_official_ability_order_stops_before_changed_native_ids(self):
        catalog = {"气闸": 76, "不屈之盾": 73}
        pack = {"abilities": [], "ability_official_ids": {"air_lock": 76}}
        self.assertEqual(gen9._ability_index(pack, catalog, {}, ["air_lock"])["air_lock"][0], "missing")

    def test_name_length_counts_the_terminator_only_once(self):
        self.assertEqual(gen9._name_bytes("魔幻假面喵"), gen9.NAME_BYTES["species"])
        self.assertEqual(gen9._name_bytes("甩不掉的气味"), gen9.NAME_BYTES["abilities"])
        self.assertGreater(gen9._name_bytes("魔幻假面喵喵"), gen9.NAME_BYTES["species"])

    def test_source_description_quotes_use_supported_game_characters(self):
        description = gen9._description_text('The name "Sada" appears.')
        self.assertEqual(description, "The name “Sada” appears.")
        from gba_tool.adapters import encode_text
        self.assertTrue(encode_text(description).endswith(b"\xff"))

    def test_pack_covers_the_complete_ninth_generation(self):
        counts = gen9.summary(self.pack)["counts"]
        self.assertEqual(counts, {"species": 120, "moves": 69, "abilities": 47, "items": 388})
        self.assertEqual({row["national_dex"] for row in self.pack["species"]}, set(range(906, 1026)))
        self.assertEqual(len(self.pack["forms"]), 240)
        self.assertEqual(len(self.pack["mega"]), 97)
        self.assertEqual(len(self.pack["changes"]), 19)

    def test_work_split_matches_the_dataset(self):
        works = {}
        for row in self.pack["species"]:
            works[row["work"]] = works.get(row["work"], 0) + 1
        self.assertEqual(works, {"base": 105, "dlc1": 7, "dlc2": 8})

    def test_pack_records_the_pinned_source_and_file_hashes(self):
        self.assertEqual(self.pack["source"]["commit"], "201cbf9668b92cf66eabff8ba31aeef5314f6a1a")
        self.assertIn("src_data_pokemon_species_info_gen_9_families.h",
                      self.pack["provenance"]["reference_files"])
        self.assertEqual(len(self.pack["provenance"]["dataset_files"]), 7)

    def test_every_species_row_states_the_fields_it_cannot_supply(self):
        for row in self.pack["species"]:
            self.assertIn(row["status"], ("writable", "catalog"))
            if row["status"] == "writable":
                self.assertEqual(row["missing_fields"], [])
                self.assertEqual(len(row["fields"]["stats"]), 6)
                self.assertEqual(len(row["fields"]["egg_groups"]), 2)
            else:
                self.assertTrue(row["missing_fields"])

    def test_parsed_values_match_the_curated_reference(self):
        """The full pack must agree with the hand-verified entries.

        One known divergence is pinned instead of tolerated: the curated 0.5
        entry for 索财灵 carries 45/30/25/80/75/45, while the pinned header and
        the dataset both state 45/30/70/10/75/70 (chest form). The header wins.
        """
        curated = json.loads((Path(gen9.PACK_PATH).with_name("scarlet_violet.json"))
                             .read_text(encoding="utf-8-sig"))
        by_key = {row["key"]: row for row in self.pack["species"]}
        agreed, divergent = 0, set()
        for row in curated["species"]:
            full = by_key.get(row["key"])
            if full is None:
                continue
            same = all(full["fields"].get(field) == value for field, value in row["fields"].items())
            if same and sorted(set(full["type_names"])) == sorted(set(row["type_names"])):
                agreed += 1
            else:
                divergent.add(row["key"])
        self.assertGreaterEqual(agreed, 15)
        self.assertEqual(divergent, {"gimmighoul"})
        gimmighoul = by_key["gimmighoul"]
        self.assertEqual(gimmighoul["fields"]["stats"], [45, 30, 70, 10, 75, 70])

    def test_search_and_describe_are_read_only(self):
        result = gen9.search(self.pack, "厄诡椪")
        self.assertEqual([row["key"] for row in result["results"]], ["ogerpon"])
        detail = gen9.describe(self.pack, "species", 1017)
        self.assertEqual(detail["source_symbol"], "SPECIES_OGERPON_TEAL")
        self.assertEqual(detail["fields"]["stats"], [80, 120, 84, 110, 60, 96])
        self.assertTrue(detail["forms"])

    def test_engine_limits_are_stated_next_to_the_counts(self):
        limits = gen9.summary(self.pack)["engine_limits"]
        self.assertEqual(limits["species_slots"], 120)
        self.assertIn("形态", limits["forms"])
        self.assertIn("星晶", limits["stellar_type"])

    def test_rejects_a_pack_with_duplicate_keys(self):
        broken = json.loads(json.dumps(self.pack))
        broken["items"].append(dict(broken["items"][0]))
        with self.assertRaises(RomError):
            gen9.validate_pack(broken)


class PlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = gen9.load_pack()
        cls._tmp = tempfile.TemporaryDirectory(prefix="gba-gen9-plan-")
        cls.project = project_in(Path(cls._tmp.name) / "project")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_plan_names_every_target_id_without_writing(self):
        before = bytes(self.project.rom.data)
        plan = gen9.plan(self.project, {"species": ["sprigatito", "floragato"],
                                        "moves": ["aqua_cutter"], "abilities": ["earth_eater"],
                                        "items": ["ability_shield"]})
        self.assertTrue(plan["ok"])
        targets = {(entry["kind"], entry["key"]): entry["target_id"]
                   for entry in plan["entries"] if entry["action"] == "add"}
        self.assertEqual(targets[("species", "sprigatito")], 1200)
        self.assertEqual(targets[("species", "floragato")], 1201)
        self.assertEqual(targets[("moves", "aqua_cutter")], 938)
        self.assertEqual(targets[("abilities", "earth_eater")], 342)
        self.assertEqual(targets[("items", "ability_shield")], 800)
        self.assertEqual(bytes(self.project.rom.data), before)

    def test_plan_resolves_a_level_evolution_inside_the_batch(self):
        plan = gen9.plan(self.project, {"species": ["sprigatito", "floragato"]})
        first = [entry for entry in plan["entries"] if entry["key"] == "sprigatito"][0]
        self.assertEqual(first["evolution"]["status"], "resolved")
        self.assertEqual(first["evolution"]["rows"][0]["target"], 1201)
        last = [entry for entry in plan["entries"] if entry["key"] == "floragato"][0]
        self.assertEqual(last["evolution"]["status"], "deferred")

    def test_plan_refuses_a_display_name_that_cannot_fit(self):
        plan = gen9.plan(self.project, {"species": [{"key": "meowscarada", "name": "魔幻假面喵喵"}]})
        entry = plan["entries"][0]
        self.assertEqual(entry["action"], "refuse")
        self.assertIn("11", entry["reason"])

    def test_unimplemented_item_uses_safe_description_and_no_hold_effect(self):
        pack = gen9.load_pack()
        entry = next(row for row in pack["items"] if row["key"] == "ability_shield")
        entry["use"] = "Unsupported emoji: 🙂"
        before = self.project.rom.data
        plan = gen9.plan(self.project, {"items": ["ability_shield"]}, pack=pack)
        self.assertEqual(plan["entries"][0]["action"], "add")
        self.assertEqual(plan["entries"][0]["fields"]["description"], "效果待实现")
        self.assertEqual(plan["entries"][0]["fields"]["hold_effect"], 0)
        self.assertEqual(self.project.rom.data, before)

    def test_plan_accepts_a_shorter_name_for_a_long_species(self):
        plan = gen9.plan(self.project, {"species": [{"key": "meowscarada", "name": "假面喵"}]})
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["entries"][0]["name"], "假面喵")
        self.assertEqual(plan["entries"][0]["fields"]["name"], "假面喵")

    def test_ability_ids_follow_existing_and_accepted_rows(self):
        plan = gen9.plan(self.project, {
            "abilities": ["sharpness", "earth_eater", {"key": "protosynthesis", "name": "古代充能"}],
            "species": ["great_tusk"],
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertTrue(plan["ok"])
        self.assertEqual((by_key["sharpness"]["action"], by_key["sharpness"]["target_id"]),
                         ("exists", 79))
        self.assertEqual(by_key["protosynthesis"]["target_id"], 343)
        self.assertEqual(by_key["protosynthesis"]["fields"]["name"], "古代充能")
        self.assertEqual(by_key["great_tusk"]["fields"]["abilities"], [343] * 3)
        self.assertEqual(plan["counts"]["needed"]["abilities"], 2)

    def test_rejected_ability_cannot_supply_a_species_id_or_reserve_a_slot(self):
        plan = gen9.plan(self.project, {
            "abilities": [{"key": "earth_eater", "name": "这个特性的名称太长了"},
                          "protosynthesis"],
            "species": ["orthworm", "great_tusk"],
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertEqual(by_key["earth_eater"]["action"], "refuse")
        self.assertNotIn("target_id", by_key["earth_eater"])
        self.assertEqual(by_key["orthworm"]["action"], "refuse")
        self.assertEqual(by_key["protosynthesis"]["status"], "native_slot")
        self.assertEqual(by_key["great_tusk"]["action"], "refuse")

    def test_first_new_ability_must_use_the_native_earth_eater_slot(self):
        bad = gen9.plan(self.project, {"abilities": ["protosynthesis"]})["entries"][0]
        self.assertEqual((bad["action"], bad["status"]), ("refuse", "native_slot"))
        good = gen9.plan(self.project, {"abilities": ["earth_eater", "protosynthesis"]})
        by_key = {entry["key"]: entry for entry in good["entries"]}
        self.assertEqual(by_key["earth_eater"]["target_id"], 342)
        self.assertEqual(by_key["protosynthesis"]["target_id"], 343)

    def test_explicit_ability_rename_uses_the_selected_existing_target(self):
        plan = gen9.plan(self.project, {
            "abilities": [{"key": "sharpness", "name": "茂盛"}],
            "species": ["veluza"], "ability_aliases": {"mold_breaker": "破格"},
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertTrue(plan["ok"])
        self.assertEqual(by_key["sharpness"]["target_id"], 65)
        self.assertEqual(by_key["veluza"]["fields"]["abilities"], [104, 104, 65])

    def test_evolution_ids_skip_refused_rows_and_refused_targets(self):
        plan = gen9.plan(self.project, {
            "species": ["sprigatito", {"key": "meowscarada", "name": "魔幻假面喵喵"}, "floragato"],
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertEqual(by_key["floragato"]["target_id"], 1201)
        self.assertEqual(by_key["sprigatito"]["evolution"]["rows"][0]["target"], 1201)
        self.assertEqual(by_key["meowscarada"]["action"], "refuse")
        self.assertEqual(by_key["floragato"]["evolution"]["status"], "deferred")
        self.assertEqual(by_key["floragato"]["evolution"]["rows"], [])

    def test_evolution_ids_support_existing_rows_renames_and_dex_numbers(self):
        plan = gen9.plan(self.project, {
            "species": [{"key": "sprigatito", "name": "小火龙"}, 907,
                        {"key": 908, "name": "假面喵"}],
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertTrue(plan["ok"])
        self.assertEqual((by_key["sprigatito"]["action"], by_key["sprigatito"]["target_id"]),
                         ("exists", 4))
        self.assertEqual(by_key["floragato"]["target_id"], 1200)
        self.assertEqual(by_key["meowscarada"]["target_id"], 1201)
        self.assertEqual(by_key["floragato"]["evolution"]["rows"][0]["target"], 1201)
        self.assertEqual(by_key["meowscarada"]["fields"]["name"], "假面喵")

    def test_evolution_target_can_be_an_existing_renamed_selection(self):
        plan = gen9.plan(self.project, {
            "species": [906, {"key": 907, "name": "小火龙"}],
        })
        first = next(entry for entry in plan["entries"] if entry["key"] == "sprigatito")
        self.assertEqual(first["evolution"]["rows"][0]["target"], 4)
        self.assertEqual(plan["counts"]["needed"]["species"], 1)

    def test_duplicate_canonical_selection_is_rejected_without_writing(self):
        before = self.project.rom.data
        for selection in ({"species": [906, "sprigatito"]},
                          {"abilities": ["earth_eater", {"key": "earth_eater", "name": "土食"}]}):
            with self.subTest(selection=selection), self.assertRaisesRegex(RomError, "Duplicate selection"):
                gen9.plan(self.project, selection)
        self.assertEqual(self.project.rom.data, before)

    def test_different_keys_with_same_batch_name_refuse_the_later_entity(self):
        before = self.project.rom.data
        plan = gen9.plan(self.project, {
            "abilities": [{"key": "earth_eater", "name": "同名特性"},
                          {"key": "protosynthesis", "name": "同名特性"}],
            "moves": [{"key": "jet_punch", "name": "同名招式"},
                      {"key": "aqua_cutter", "name": "同名招式"}],
            "items": [{"key": "ability_shield", "name": "同名道具"},
                      {"key": "clear_amulet", "name": "同名道具"}],
            "species": [{"key": 906, "name": "同名怪"}, {"key": 907, "name": "同名怪"}],
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertFalse(plan["ok"])
        self.assertEqual(plan["counts"]["needed"], {kind: 1 for kind in gen9.SECTIONS})
        for key in ("protosynthesis", "aqua_cutter", "clear_amulet", "floragato"):
            self.assertEqual(by_key[key]["action"], "refuse")
            self.assertEqual(by_key[key]["status"], "name_collision")
            self.assertNotIn("target_id", by_key[key])
        self.assertEqual(by_key["sprigatito"]["evolution"]["rows"], [])
        self.assertEqual(self.project.rom.data, before)

    def test_name_conflict_cannot_implicitly_resolve_to_a_different_existing_ability(self):
        plan = gen9.plan(self.project, {
            "abilities": [{"key": "earth_eater", "name": "锋锐"}, "sharpness"],
            "species": ["veluza"], "ability_aliases": {"mold_breaker": "破格"},
        })
        by_key = {entry["key"]: entry for entry in plan["entries"]}
        self.assertEqual(by_key["earth_eater"]["action"], "exists")
        self.assertEqual(by_key["sharpness"]["status"], "name_collision")
        self.assertEqual(by_key["veluza"]["action"], "refuse")
        self.assertEqual(plan["counts"]["needed"]["species"], 0)

    def test_plan_explains_a_name_the_rom_charset_cannot_encode(self):
        # 椪 is three characters but absent from the ROM character table, so the
        # refusal must talk about the charset instead of a bogus byte count.
        plan = gen9.plan(self.project, {"species": [{"key": "ogerpon"}]})
        entry = plan["entries"][0]
        self.assertEqual(entry["action"], "refuse")
        self.assertEqual(entry["status"], "name")
        self.assertIn("字符表", entry["reason"])
        self.assertNotIn("None", entry["reason"])

    def test_plan_refuses_an_unresolvable_legacy_ability(self):
        plan = gen9.plan(self.project, {"species": ["maschiff"]})
        entry = plan["entries"][0]
        self.assertEqual(entry["action"], "refuse")
        self.assertIn("stakeout", entry["reason"])

    def test_plan_asks_for_the_gen9_ability_in_the_same_batch(self):
        plan = gen9.plan(self.project, {"species": ["great_tusk"]})
        entry = plan["entries"][0]
        self.assertEqual(entry["action"], "refuse")
        self.assertIn("abilities", entry["reason"])

    def test_plan_accepts_an_explicit_ability_alias(self):
        plan = gen9.plan(self.project, {"species": [{"key": "tandemaus",
                                                     "abilities": {"run_away": "逃跑",
                                                                   "pickup": "捡拾",
                                                                   "own_tempo": "我行我素"}}]})
        self.assertTrue(plan["ok"], plan["entries"][0]["reason"])
        self.assertEqual(plan["entries"][0]["fields"]["abilities"], [50, 53, 20])

    def test_plan_accounts_for_the_expanded_388_item_capacity(self):
        keys = [row["key"] for row in self.pack["items"]]
        plan = gen9.plan(self.project, {"items": keys})
        self.assertTrue(plan["capacity_ok"])
        self.assertGreaterEqual(plan["counts"]["needed"]["items"], 300)
        self.assertLessEqual(plan["counts"]["needed"]["items"], len(keys))
        self.assertEqual(plan["counts"]["remaining"]["items"], 388)
        self.assertNotIn("items", plan["overflow"])

    def test_alias_template_lists_only_unresolved_slugs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "aliases.json"
            report = gen9.alias_template(self.project, path, self.pack)
            payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["format"], "gba-gen9-ability-aliases-1")
        self.assertEqual(len(payload["aliases"]), report["unresolved"])
        self.assertNotIn("overgrow", payload["aliases"])
        self.assertIn("stakeout", payload["aliases"])


class ImportTests(unittest.TestCase):
    def setUp(self):
        require_rom(self)

    def test_import_writes_stats_types_abilities_and_capacity(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-apply-") as tmp:
            project = project_in(Path(tmp) / "project")
            before = project.rom.data
            report = gen9.apply(project, {"species": ["sprigatito"],
                                          "moves": ["aqua_cutter"],
                                          "abilities": ["earth_eater"],
                                          "items": ["ability_shield"]})
            self.assertTrue(report["applied"])
            self.assertEqual(capacity.current_counts(project.rom),
                             {"species": 1, "moves": 1, "abilities": 1, "items": 1})
            species = project.adapter.get_record("species", 1200)
            self.assertEqual(species["name"], "新叶喵")
            self.assertEqual(species["stats"], [40, 61, 54, 65, 45, 45])
            self.assertEqual(species["types"], [12, 12])
            self.assertEqual(species["abilities"], [65, 65, 80])
            self.assertEqual(species["egg_groups"], [5, 7])
            moves = project.adapter.get_record("moves", 938)
            self.assertEqual((moves["name"], moves["power"], moves["accuracy"], moves["pp"]),
                             ("水波刀", 70, 100, 20))
            self.assertEqual(moves["type"], 11)
            self.assertEqual(project.adapter.get_record("items", 800)["hold_effect"], 0)
            verification = gen9.verify(project, report)
            self.assertEqual(verification["status"], "pass", verification["checks"])
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
            self.assertEqual(len(project.rom.history), 1)
            applied = project.rom.data
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, [])
            self.assertEqual(project.rom.recycled_ranges, [])
            project.rom.redo()
            self.assertEqual(project.rom.data, applied)

    def test_content_failure_rolls_back_completed_capacity_growth(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-failure-") as tmp:
            project = project_in(Path(tmp) / "project")
            before = project.rom.data
            update_record = project.adapter.update_record

            def fail_after_content_write(table, index, fields):
                update_record(table, index, fields)
                if fields.get("name") == "新叶喵":
                    self.assertEqual(capacity.current_counts(project.rom),
                                     {"species": 2, "moves": 0, "abilities": 1, "items": 0})
                    self.assertEqual(project.adapter.get_record("species", index)["name"], "新叶喵")
                    raise RomError("forced content failure")

            with patch.object(project.adapter, "update_record", side_effect=fail_after_content_write):
                with self.assertRaisesRegex(RomError, "forced content failure"):
                    gen9.apply(project, {"species": ["sprigatito", "floragato"],
                                         "abilities": ["earth_eater"]})
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, [])
            self.assertEqual(project.rom.recycled_ranges, [])
            self.assertEqual(project.rom.history, [])
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])

    def test_import_rolls_back_everything_when_one_entry_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-abort-") as tmp:
            project = project_in(Path(tmp) / "project")
            before = bytes(project.rom.data)
            with self.assertRaises(RomError):
                gen9.apply(project, {"species": ["sprigatito", "maschiff"]})
            self.assertEqual(bytes(project.rom.data), before)
            self.assertEqual(capacity.current_counts(project.rom),
                             {"species": 0, "moves": 0, "abilities": 0, "items": 0})

    def test_import_survives_save_and_reopen(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-save-") as tmp:
            directory = Path(tmp) / "project"
            project = project_in(directory)
            report = gen9.apply(project, {"species": ["pawmi", "pawmo"],
                                          "abilities": ["earth_eater"]})
            expected = bytes(project.rom.data)
            project.save()
            reopened = Project.open(directory)
            self.assertEqual(bytes(reopened.rom.data), expected)
            self.assertEqual(reopened.adapter.get_record("species", 1200)["name"], "布拨")
            self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
            self.assertEqual(gen9.verify(reopened, report)["status"], "pass")

    def test_skip_refused_uses_actual_ability_species_and_evolution_ids(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-skip-ids-") as tmp:
            project = project_in(Path(tmp) / "project")
            report = gen9.apply(project, {
                "abilities": ["sharpness", {"key": "lingering_aroma", "name": "这个特性的名称太长了"},
                              {"key": "earth_eater", "name": "土食"}],
                "species": [{"key": "meowscarada", "name": "魔幻假面喵喵"}, 968, 906, 907],
            }, skip_refused=True)
            self.assertEqual(len(report["refused"]), 2)
            self.assertEqual(capacity.current_counts(project.rom),
                             {"species": 3, "moves": 0, "abilities": 1, "items": 0})
            self.assertEqual(project.adapter.get_record("abilities", 342)["name"], "土食")
            self.assertEqual(project.adapter.get_record("species", 1200)["abilities"], [342, 342, 8])
            evolution = project.adapter.get_record("evolutions", 1201)["evolutions"]
            self.assertEqual([row["target"] for row in evolution if row["method"]], [1202])
            last = project.adapter.get_record("evolutions", 1202)["evolutions"]
            self.assertEqual([row for row in last if row["method"]], [])
            self.assertEqual(gen9.verify(project, report)["status"], "pass")
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])

    def test_skip_refused_name_conflicts_preserve_distinct_species_and_ability_links(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-skip-names-") as tmp:
            project = project_in(Path(tmp) / "project")
            report = gen9.apply(project, {
                "abilities": [{"key": "earth_eater", "name": "土食"},
                              {"key": "protosynthesis", "name": "土食"}],
                "species": [{"key": 906, "name": "同名怪"}, {"key": 907, "name": "同名怪"},
                            "orthworm", "great_tusk"],
            }, skip_refused=True)
            self.assertEqual(len(report["refused"]), 3)
            self.assertEqual(capacity.current_counts(project.rom),
                             {"species": 2, "moves": 0, "abilities": 1, "items": 0})
            self.assertEqual(project.adapter.get_record("species", 1200)["name"], "同名怪")
            self.assertEqual(project.adapter.get_record("species", 1201)["name"], "拖拖蚓")
            self.assertEqual(project.adapter.get_record("species", 1201)["abilities"], [342, 342, 8])
            evolutions = project.adapter.get_record("evolutions", 1200)["evolutions"]
            self.assertEqual([row for row in evolutions if row["method"]], [])
            self.assertEqual(gen9.verify(project, report)["status"], "pass")

    def test_bulk_import_of_the_resolvable_species_subset(self):
        """Every species the planner accepts must survive a single transaction."""
        with tempfile.TemporaryDirectory(prefix="gba-gen9-bulk-") as tmp:
            project = project_in(Path(tmp) / "project")
            pack = gen9.load_pack()
            selection = {"species": [row["key"] for row in pack["species"]],
                         "abilities": ["earth_eater"] + [row["key"] for row in pack["abilities"]
                                                         if row["key"] != "earth_eater"]}
            plan = gen9.plan(project, selection)
            accepted = [entry["key"] for entry in plan["entries"]
                        if entry["action"] == "add" and entry["kind"] == "species"]
            self.assertGreaterEqual(len(accepted), 60)
            report = gen9.apply(project, selection, skip_refused=True)
            self.assertEqual(gen9.verify(project, report)["status"], "pass")
            self.assertEqual(capacity.current_counts(project.rom)["species"], len(accepted))
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])

    def test_import_refuses_a_whole_batch_that_exceeds_capacity(self):
        with tempfile.TemporaryDirectory(prefix="gba-gen9-cap-") as tmp:
            project = project_in(Path(tmp) / "project")
            pack = gen9.load_pack()
            template = pack["items"][0]
            pack["items"] = [{**template, "key": f"capacity_fixture_{index}", "name": f"Item{index}"}
                             for index in range(389)]
            before = bytes(project.rom.data)
            with self.assertRaises(RomError) as caught:
                gen9.apply(project, {"items": [row["key"] for row in pack["items"]]}, pack=pack)
            self.assertIn("容量", str(caught.exception))
            self.assertEqual(bytes(project.rom.data), before)


if __name__ == "__main__":
    unittest.main()
