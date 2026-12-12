"""Scarlet/Violet reference-pack expansion: facts, mappings and engine wiring."""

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
from gba_tool import content_config
from gba_tool.adapters import ULTIMATE_SHA256
from gba_tool.cli import execute
from gba_tool.project import Project
from gba_tool.reference_data import (
    UE55_EVOLUTION_METHODS, UE55_TYPES, import_reference, load_reference_pack,
    prepare_reference, reference_blueprint, reference_catalog, validate_reference_pack,
)
from gba_tool.rom import RomError, RomImage


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "references" / "scarlet-violet"
ARENA = (0x1F80000, 0x2000000)
ARENA_NOTE = "TEST-ONLY reference blueprint fixture; FF bytes are not gameplay evidence"
LOCAL_SOURCES = {
    "include/constants/abilities.h": "include_constants_abilities.h",
    "include/constants/moves.h": "include_constants_moves.h",
    "include/constants/pokedex.h": "include_constants_pokedex.h",
    "include/constants/pokemon.h": "include_constants_pokemon.h",
    "include/constants/items.h": "include_constants_items.h",
    "src/data/abilities.h": "src_data_abilities.h",
    "src/data/moves_info.h": "src_data_moves_info.h",
    "src/data/items.h": "src_data_items.h",
    "src/data/pokemon/species_info/gen_9_families.h": "src_data_pokemon_species_info_gen_9_families.h",
}


def real_rom():
    return verified_rom_path()


def source_block(text, symbol, prefix):
    marker = f"[{prefix}_{symbol.upper()}] ="
    start = text.index(marker)
    following = re.search(r"\n\s*\[" + prefix + r"_[A-Z0-9_]+\]\s*=", text[start + len(marker):])
    end = start + len(marker) + following.start() if following else len(text)
    return text[start:end]


class ReferencePackFacts(unittest.TestCase):
    def test_pack_has_bounded_sections_and_pinned_source(self):
        pack = load_reference_pack()
        self.assertEqual(validate_reference_pack(pack), [])
        self.assertEqual(pack["source"]["commit"], "201cbf9668b92cf66eabff8ba31aeef5314f6a1a")
        self.assertEqual({key: len(pack[key]) for key in ("species", "moves", "abilities", "items")},
                         {"species": 21, "moves": 10, "abilities": 9, "items": 7})
        self.assertEqual([row["key"] for row in pack["species"][:3]],
                         ["sprigatito", "floragato", "meowscarada"])
        self.assertEqual(pack["moves"][0]["key"], "aqua_cutter")
        self.assertEqual(pack["abilities"][0]["key"], "earth_eater")
        catalog = reference_catalog()
        self.assertEqual(catalog["counts"], {"species": 21, "moves": 10, "abilities": 9, "items": 7})
        self.assertEqual(UE55_TYPES["FAIRY"], 23)
        by_key = {row["key"]: row for row in catalog["tables"]["species"]}
        self.assertEqual(by_key["tinkatink"]["types"], ["FAIRY", "STEEL"])
        self.assertEqual(by_key["tadbulb"]["evolution"]["method"], "EVO_ITEM")
        self.assertFalse(by_key["tadbulb"]["evolution"]["writable"])
        self.assertFalse(by_key["pawmo"]["evolution"]["writable"])

    def test_new_source_snapshots_match_provenance_hashes(self):
        if not EVIDENCE.exists():
            self.skipTest("Source evidence snapshot unavailable")
        provenance = json.loads((EVIDENCE / "provenance.json").read_text(encoding="utf-8"))
        self.assertEqual(set(provenance["files"]), set(LOCAL_SOURCES))
        for relative, expected in provenance["files"].items():
            local = EVIDENCE / LOCAL_SOURCES[relative]
            self.assertTrue(local.exists(), relative)
            self.assertEqual(hashlib.sha256(local.read_bytes()).hexdigest(), expected, relative)

    def test_all_starter_facts_match_pinned_species_header(self):
        text = (EVIDENCE / "src_data_pokemon_species_info_gen_9_families.h").read_text(encoding="utf-8")
        pack = load_reference_pack()
        stat_keys = ("baseHP", "baseAttack", "baseDefense", "baseSpeed", "baseSpAttack", "baseSpDefense")
        ev_bits = {"evYield_HP": 0, "evYield_Attack": 2, "evYield_Defense": 4,
                   "evYield_Speed": 6, "evYield_SpAttack": 8, "evYield_SpDefense": 10}
        egg_groups = {"EGG_GROUP_FIELD": 5, "EGG_GROUP_GRASS": 7,
                      "EGG_GROUP_FLYING": 4, "EGG_GROUP_WATER_1": 2,
                      "EGG_GROUP_FAIRY": 6, "EGG_GROUP_BUG": 3,
                      "EGG_GROUP_NO_EGGS_DISCOVERED": 15}
        for row in pack["species"]:
            with self.subTest(species=row["key"]):
                symbol = row["source_symbol"].removeprefix("SPECIES_")
                block = source_block(text, symbol, "SPECIES")
                stats = [int(re.search(r"\." + key + r"\s*=\s*(\d+)", block)[1]) for key in stat_keys]
                self.assertEqual(row["fields"]["stats"], stats)
                self.assertEqual(row["fields"]["catch_rate"], int(re.search(r"\.catchRate\s*=\s*(\d+)", block)[1]))
                source_exp = int(re.search(r"\.expYield\s*=\s*(\d+)", block)[1])
                self.assertEqual(source_exp, row.get("source_exp_yield", row["fields"]["exp_yield"]))
                self.assertEqual(row["fields"]["exp_yield"], min(source_exp, 255))
                ev = re.search(r"\.evYield_(\w+)\s*=\s*(\d+)", block)
                self.assertEqual(row["fields"]["ev_yield"], int(ev[2]) << ev_bits["evYield_" + ev[1]])
                groups = [egg_groups[name] for name in re.findall(r"EGG_GROUP_[A-Z0-9_]+",
                          re.search(r"\.eggGroups\s*=\s*MON_EGG_GROUPS\(([^)]*)\)", block)[1])]
                if len(groups) == 1:
                    groups *= 2
                self.assertEqual(row["fields"]["egg_groups"], groups)
                types = re.search(r"\.types\s*=\s*MON_TYPES\(([^)]*)\)", block)[1]
                symbols = [item.strip().removeprefix("TYPE_") for item in types.split(",")]
                expected_types = [symbols[0], symbols[0]] if len(symbols) == 1 else symbols
                self.assertEqual(row["type_names"], expected_types)
                evolution = row["evolution_reference"]
                if evolution is None:
                    self.assertNotIn(".evolutions = EVOLUTION", block)
                elif evolution["method"] == "EVO_ITEM":
                    line = re.search(r"\.evolutions\s*=\s*EVOLUTION\(\{(EVO_ITEM),\s*(ITEM_[A-Z0-9_]+),\s*(SPECIES_[A-Z0-9_]+)", block)
                    self.assertEqual((line[1], line[3]),
                                     ("EVO_ITEM", evolution["target_symbol"]))
                    self.assertEqual(line[2], "ITEM_THUNDER_STONE")
                    self.assertEqual(evolution["item"], "雷之石")
                else:
                    pattern = (r"\.evolutions\s*=\s*EVOLUTION\(\{(" + evolution["method"]
                               + r"),\s*(\d+),\s*(SPECIES_[A-Z0-9_]+)")
                    line = re.search(pattern, block)
                    self.assertEqual((line[1], int(line[2]), line[3]),
                                     (evolution["method"], evolution["level"],
                                      evolution["target_symbol"]))
                    if evolution.get("conditions"):
                        self.assertIn("CONDITIONS(", block)

    def test_move_and_item_facts_match_pinned_headers(self):
        moves_text = (EVIDENCE / "src_data_moves_info.h").read_text(encoding="utf-8")
        items_text = (EVIDENCE / "src_data_items.h").read_text(encoding="utf-8")
        constants = (EVIDENCE / "include_constants_moves.h").read_text(encoding="utf-8")
        item_constants = (EVIDENCE / "include_constants_items.h").read_text(encoding="utf-8")
        pack = load_reference_pack()
        for row in pack["moves"]:
            with self.subTest(move=row["key"]):
                symbol = row["source_symbol"].removeprefix("MOVE_")
                block = source_block(moves_text, symbol, "MOVE")
                for field in ("power", "accuracy", "pp", "priority"):
                    line = next(line for line in block.splitlines() if line.strip().startswith("." + field + " "))
                    # Macro expressions end with the non-Champions branch value.
                    self.assertEqual(row["fields"][field], int(re.findall(r"\d+", line)[-1]), (row["key"], field))
                self.assertIn(".effect = " + row["reference_effect"], block)
                self.assertIn("TYPE_" + row["type_name"], block)
                self.assertIn("DAMAGE_CATEGORY_" + row["category_name"], block)
                self.assertEqual(int(re.search(r"\b" + row["source_symbol"] + r"\s*=\s*(\d+)", constants)[1]),
                                 row["source_enum_id"])
        for row in pack["items"]:
            with self.subTest(item=row["key"]):
                symbol = row["source_symbol"].removeprefix("ITEM_")
                block = source_block(items_text, symbol, "ITEM")
                self.assertEqual(int(re.search(r"\.price\s*=\s*(\d+)", block)[1]), row["price"])
                self.assertIn(".holdEffect = " + row["source_hold_effect"], block)
                description = re.search(r"\.description\s*=\s*COMPOUND_STRING\((.*?)\),\n", block, re.S)
                joined = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', description[1])).replace("\\n", " ")
                self.assertEqual(re.sub(r"\s+", " ", joined).strip(), row["source_description"])
                self.assertEqual(int(re.search(r"\b" + row["source_symbol"] + r"\s*=\s*(\d+)", item_constants)[1]),
                                 row["source_enum_id"])
                self.assertTrue(row["needs_native"])
                self.assertFalse(row["effect_mapping"]["supported"])


class ReferenceMappingTests(unittest.TestCase):
    def adapter(self, species=None):
        records = {"species": species or [], "moves": [],
                   "abilities": [{"id": 65, "name": "茂盛"}, {"id": 66, "name": "猛火"},
                                 {"id": 67, "name": "激流"}, {"id": 80, "name": "变幻自如"},
                                 {"id": 109, "name": "纯朴"}, {"id": 78, "name": "自信过度"},
                                 {"id": 79, "name": "锋锐"}],
                   "items": []}
        return SimpleNamespace(id="ultimate-emerald-55", rom=SimpleNamespace(sha256=ULTIMATE_SHA256),
                               records=lambda table: records[table])

    def test_type_and_evolution_mappings_match_real_rom_records(self):
        source = real_rom()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        from gba_tool.adapters import UltimateEmerald55Adapter
        adapter = UltimateEmerald55Adapter(RomImage.from_file(source))
        probes = {"NORMAL": (0, 16), "FIGHTING": (1, 66), "FLYING": (2, 6), "POISON": (3, 1),
                  "GROUND": (4, 74), "ROCK": (5, 74), "BUG": (6, 10), "GHOST": (7, 92),
                  "STEEL": (8, 81), "FIRE": (10, 4), "WATER": (11, 7), "GRASS": (12, 1),
                  "ELECTRIC": (13, 25), "PSYCHIC": (14, 63), "ICE": (15, 220),
                  "DRAGON": (16, 147), "DARK": (17, 197), "FAIRY": (23, 35)}
        self.assertEqual(set(probes), set(UE55_TYPES))
        for name, (value, species) in probes.items():
            with self.subTest(type=name):
                self.assertEqual(UE55_TYPES[name], value)
                self.assertIn(value, adapter.get_record("species", species)["types"])
        self.assertEqual(UE55_EVOLUTION_METHODS, {"EVO_LEVEL": 4})
        self.assertEqual(adapter.get_record("evolutions", 1)["evolutions"][0]["method"], 4)

    def test_all_starter_types_and_abilities_resolve_by_name(self):
        adapter = self.adapter()
        expected = {"sprigatito": ([12, 12], [65, 65, 80]),
                    "meowscarada": ([12, 17], [65, 65, 80]),
                    "fuecoco": ([10, 10], [66, 66, 109]),
                    "skeledirge": ([10, 7], [66, 66, 109]),
                    "quaxly": ([11, 11], [67, 67, 78]),
                    "quaquaval": ([11, 1], [67, 67, 78])}
        for key, (types, abilities) in expected.items():
            with self.subTest(species=key):
                plan = prepare_reference(adapter, "species", key)
                self.assertEqual((plan["fields"]["types"], plan["fields"]["abilities"]), (types, abilities))

    def test_evolution_is_deferred_then_resolved_when_target_exists(self):
        plan = prepare_reference(self.adapter(), "species", "sprigatito")
        self.assertEqual(plan["evolution"]["status"], "deferred")
        self.assertEqual(plan["evolution"]["reference"]["native_method"], 4)
        self.assertEqual(plan["evolution"]["rows"], [])
        adapter = self.adapter([{"id": 25, "name": "蒂蕾喵"}])
        resolved = prepare_reference(adapter, "species", "sprigatito")["evolution"]
        self.assertEqual(resolved["status"], "resolved")
        self.assertEqual(resolved["rows"], [{"method": 4, "qualifier": 0, "parameter": 16,
                                            "target": 25, "auxiliary": 0}])
        rom = RomImage(bytes(192))
        adapter.update_record = Mock()
        adapter.get_record = lambda table, index: {"id": index}
        project = SimpleNamespace(adapter=adapter, rom=rom,
                                  add_species=Mock(return_value={"id": 1200}), validate=lambda: [])
        import_reference(project, "species", "sprigatito")
        self.assertEqual(adapter.update_record.call_args_list[0].args,
                         ("evolutions", 1200, {"evolutions": resolved["rows"]}))

    def test_unreviewed_entries_stay_read_only_and_items_need_explicit_opt_in(self):
        adapter = self.adapter()
        for table, key in (("moves", "salt_cure"), ("abilities", "purifying_salt")):
            plan = prepare_reference(adapter, table, key)
            self.assertTrue(plan["needs_native"])
            self.assertFalse(plan["can_import"])
        project = SimpleNamespace(adapter=adapter, add_item=Mock(return_value={"id": 800}),
                                  add_move=Mock(), add_ability=Mock())
        item_plan = prepare_reference(adapter, "items", "clear_amulet")
        self.assertEqual(item_plan["placeholder"]["template_id"], 181)
        self.assertEqual(item_plan["placeholder"]["fields"]["price"], 30000)
        with self.assertRaisesRegex(RomError, "explicit placeholder opt-in"):
            import_reference(project, "items", "clear_amulet")
        project.add_item.assert_not_called()
        import_reference(project, "items", "clear_amulet", placeholder=True)
        template, fields = project.add_item.call_args.args
        self.assertEqual((template, fields["name"], fields["description"]),
                         (181, "清净坠饰", "效果待实现"))
        self.assertEqual(fields["hold_effect"], 0)

    def test_custom_json_cannot_certify_item_effect_or_rom_offsets(self):
        pack = load_reference_pack()
        for mutate in (lambda p: p["items"][0].update(needs_native=False),
                       lambda p: p["items"][0]["effect_mapping"].update(supported=True),
                       lambda p: p["items"][0]["acquisition"].update(target_path="shop_inventory"),
                       lambda p: p["species"][0]["fields"].update(rom_offset=0xF186E0),
                       lambda p: p["moves"][1]["fields"].update(effect=215)):
            changed = copy.deepcopy(pack)
            mutate(changed)
            with self.assertRaises(RomError):
                validate_reference_pack(changed)

    def test_blueprint_rejects_unreviewed_entries_and_undeclared_placeholders(self):
        adapter = self.adapter()
        project = SimpleNamespace(adapter=adapter)
        with self.assertRaisesRegex(RomError, "no reviewed native mapping"):
            reference_blueprint(project, {"move": "salt_cure"})
        with self.assertRaisesRegex(RomError, "allow_item_placeholder"):
            reference_blueprint(project, {"item": "clear_amulet"})
        with self.assertRaisesRegex(RomError, "Unknown reference selection"):
            reference_blueprint(project, {"pokemon": "sprigatito"})

    def test_catalog_cli_is_read_only(self):
        result = execute(SimpleNamespace(command="sv-catalog", kind="moves"))
        self.assertEqual(len(result), 10)
        self.assertEqual(result[0]["key"], "aqua_cutter")
        self.assertEqual(result[1]["effect_description"], "每回合令对手持续损失体力；对钢属性和水属性造成双倍伤害。")


class AppliedBlueprintRegressions(unittest.TestCase):
    """Bugs found by exercising the default project, not just fresh fixtures."""

    def project(self, temporary, name="p"):
        source = real_rom()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        project = Project.create(source, Path(temporary) / name)
        project.approve_free(*ARENA, ARENA_NOTE)
        return project

    def test_second_blueprint_replaces_active_species_fields_and_verifies(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            import_reference(project, "species", "sprigatito")
            self.assertEqual(project.adapter.get_record("species", 1200)["name"], "新叶喵")
            blueprint = reference_blueprint(project, {"species": "quaxly"})
            applied = content_config.apply(project, blueprint)
            self.assertEqual(applied["transaction"], "Apply verified content blueprint")
            report = content_config.verify(project, blueprint)
            self.assertEqual(report["status"], "pass",
                             [check for check in report["checks"] if check["status"] == "fail"])
            record = project.adapter.get_record("species", 1200)
            self.assertEqual((record["name"], record["types"], record["stats"]),
                             ("润水鸭", [11, 11], [55, 65, 45, 50, 50, 45]))
            self.assertEqual(record["abilities"], [67, 67, 78])
            before = bytes(project.rom.data)
            project.save()
            self.assertEqual(bytes(Project.open(project.directory).rom.data), before)
            project.rom.undo()
            self.assertEqual(project.adapter.get_record("species", 1200)["name"], "新叶喵")

    def test_no_op_blueprint_is_refused_without_a_journal_entry(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            blueprint = reference_blueprint(project, {"species": "sprigatito"})
            content_config.apply(project, blueprint)
            history = len(project.rom.history)
            data = bytes(project.rom.data)
            with self.assertRaisesRegex(RomError, "produced no ROM changes"):
                content_config.apply(project, blueprint)
            self.assertEqual(len(project.rom.history), history)
            self.assertEqual(bytes(project.rom.data), data)

    def test_explicit_evolution_target_writes_a_real_native_row(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            plan = prepare_reference(project.adapter, "species", "sprigatito", evolution_target=25)
            self.assertEqual(plan["evolution"]["status"], "resolved_explicit")
            self.assertFalse(plan["evolution"]["target_is_reference_chain"])
            self.assertEqual(plan["evolution"]["native_row_template"]["parameter"], 16)
            record = import_reference(project, "species", "sprigatito", evolution_target=25)
            self.assertEqual(record["id"], 1200)
            row = project.adapter.get_record("evolutions", 1200)["evolutions"][0]
            self.assertEqual(row, {"method": 4, "qualifier": 0, "parameter": 16,
                                   "target": 25, "auxiliary": 0})
            self.assertEqual(project.adapter.get_record("species", 25)["name"], "皮卡丘")
            self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])

    def test_evolution_target_must_be_an_existing_unreserved_species(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            for value in (0, 412, 1201, 99999):
                with self.subTest(target=value):
                    with self.assertRaises(RomError):
                        prepare_reference(project.adapter, "species", "sprigatito", evolution_target=value)
            self.assertEqual(len(project.rom.history), 0)
            self.assertEqual(bytes(project.rom.data), bytes(project.rom.source))

    def test_occupied_species_slot_gives_an_actionable_error(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            import_reference(project, "species", "sprigatito")
            history = len(project.rom.history)
            with self.assertRaisesRegex(RomError, "1200 已被"):
                import_reference(project, "species", "quaxly")
            self.assertEqual(len(project.rom.history), history)
            self.assertEqual(project.adapter.get_record("species", 1200)["name"], "新叶喵")


class ReferenceBlueprintIntegration(unittest.TestCase):
    def test_blueprint_applies_four_categories_and_verifies_real_rom(self):
        source = real_rom()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        selection = {"species": "sprigatito", "move": "aqua_cutter",
                     "ability": "earth_eater", "item": "clear_amulet"}
        with TemporaryDirectory() as temporary:
            project = Project.create(source, Path(temporary) / "test-only")
            project.approve_free(*ARENA, ARENA_NOTE)
            blueprint = reference_blueprint(project, selection, allow_item_placeholder=True,
                                            wild_carriers=[{"species": 1, "slots": [800, 0]}])
            self.assertEqual(set(blueprint) - {"format"}, {"species", "move", "ability", "item"})
            self.assertEqual(blueprint["species"]["stats"], [40, 61, 54, 65, 45, 45])
            self.assertEqual(blueprint["species"]["evolutions"], [])
            self.assertEqual(blueprint["move"]["template"], 163)
            self.assertEqual(blueprint["item"]["template"], 181)
            preflight = content_config.plan(project, blueprint)
            self.assertEqual((preflight["status"], preflight["errors"]), ("ready", []))
            result = content_config.apply(project, blueprint)
            self.assertEqual(result["validation_errors"], 0)
            report = content_config.verify(project, blueprint)
            self.assertEqual(report["status"], "pass",
                             [check for check in report["checks"] if check["status"] == "fail"])
            self.assertFalse(report["emulator_verified"])
            species = project.adapter.get_record("species", 1200)
            self.assertEqual((species["name"], species["types"], species["abilities"]),
                             ("新叶喵", [12, 12], [65, 65, 80]))
            self.assertEqual(project.adapter.get_record("moves", 938)["description"],
                             "用高压水刃劈斩，容易击中要害。")
            self.assertEqual(project.adapter.get_record("abilities", 342)["name"], "土食")
            item = project.adapter.get_record("items", 800)
            self.assertEqual((item["name"], item["price"]), ("清净坠饰", 30000))
            self.assertEqual(item["description"], "效果待实现")
            self.assertEqual(item["hold_effect"], 0)
            self.assertEqual(project.adapter.get_record("species", 1)["items"], [800, 0])
            self.assertFalse(any(project.adapter.get_record("tm", 1200)["compatible"]))
            self.assertTrue(all(not row["method"] for row in project.adapter.get_record("evolutions", 1200)["evolutions"]))
            expected = bytes(project.rom.data)
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(bytes(reopened.rom.data), expected)
            self.assertEqual(reopened.adapter.get_record("items", 800)["name"], "清净坠饰")
            while reopened.rom.history:
                reopened.rom.undo()
            self.assertEqual(bytes(reopened.rom.data), bytes(reopened.rom.source))
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), ULTIMATE_SHA256)


class ExpandedSpeciesTests(unittest.TestCase):
    """0.5.1 additions: FAIRY, read-only evolutions and real-ROM imports."""

    def project(self, temporary, name="p"):
        source = real_rom()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        project = Project.create(source, Path(temporary) / name)
        project.approve_free(*ARENA, ARENA_NOTE)
        return project

    def test_every_expanded_species_resolves_against_real_rom(self):
        source = real_rom()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        from gba_tool.adapters import UltimateEmerald55Adapter
        adapter = UltimateEmerald55Adapter(RomImage.from_file(source))
        names = {row["key"] for row in load_reference_pack()["species"]}
        self.assertEqual(len(names), 21)
        for key in names:
            with self.subTest(species=key):
                plan = prepare_reference(adapter, "species", key)
                self.assertEqual(plan["name"], plan["name"].strip())
                self.assertEqual(len(plan["fields"]["types"]), 2)
                self.assertEqual(len(plan["fields"]["abilities"]), 3)
                self.assertIsInstance(plan["evolution"]["status"], str)

    def test_read_only_evolution_methods_never_fabricate_native_rows(self):
        source = real_rom()
        if source is None:
            self.skipTest("Verified local ROM is not distributed")
        from gba_tool.adapters import UltimateEmerald55Adapter
        adapter = UltimateEmerald55Adapter(RomImage.from_file(source))
        for key in ("pawmo", "tandemaus", "tadbulb", "gimmighoul"):
            with self.subTest(species=key):
                evolution = prepare_reference(adapter, "species", key)["evolution"]
                self.assertEqual(evolution["status"], "deferred")
                self.assertEqual(evolution["rows"], [])
                self.assertIsNone(evolution["native_row_template"])
                self.assertIn("不写入进化表", evolution["reason"])
                # An explicit native target must not turn an unverified
                # trigger into a fabricated level/always-on evolution row.
                explicit = prepare_reference(adapter, "species", key,
                                             evolution_target=25)["evolution"]
                self.assertEqual(explicit["status"], "deferred")
                self.assertEqual(explicit["rows"], [])

    def test_new_species_imports_with_fairy_type_and_empty_evolution(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            record = import_reference(project, "species", "tinkatink")
            self.assertEqual(record["id"], 1200)
            self.assertEqual(record["types"], [23, 8])
            self.assertEqual(record["name"], "小锻匠")
            self.assertEqual(record["gender_ratio"], 254)
            rows = project.adapter.get_record("evolutions", 1200)["evolutions"]
            self.assertTrue(rows)
            self.assertTrue(all(not row["method"] and not row["target"] for row in rows))
            errors = [issue for issue in project.validate() if issue["severity"] == "error"]
            self.assertEqual(errors, [])

    def test_real_rom_import_of_a_plain_level_evolution_species(self):
        with TemporaryDirectory() as temporary:
            project = self.project(temporary)
            record = import_reference(project, "species", "pawmi", evolution_target=25)
            self.assertEqual(record["id"], 1200)
            self.assertEqual((record["name"], record["types"]), ("布拨", [13, 13]))
            rows = project.adapter.get_record("evolutions", 1200)["evolutions"]
            self.assertEqual(rows[0], {"method": 4, "qualifier": 0, "parameter": 18,
                                        "target": 25, "auxiliary": 0})
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])

    def test_validator_rejects_unreviewed_evolution_and_bad_friendship(self):
        pack = load_reference_pack()
        row = copy.deepcopy(next(r for r in pack["species"] if r["key"] == "pawmi"))
        bad = copy.deepcopy(pack)
        bad["species"] = [row]
        row["evolution_reference"]["method"] = "EVO_TRADE"
        with self.assertRaisesRegex(RomError, "reviewed method"):
            validate_reference_pack(bad)
        row["evolution_reference"] = {"method": "EVO_LEVEL", "level": 18,
                                      "target_symbol": "SPECIES_PAWMO"}
        row["source_friendship"] = 70
        with self.assertRaisesRegex(RomError, "source friendship must match"):
            validate_reference_pack(bad)
        del row["source_friendship"]
        row["evolution_reference"]["conditions"] = [42]
        with self.assertRaisesRegex(RomError, "conditions must be"):
            validate_reference_pack(bad)


if __name__ == "__main__":
    unittest.main()
