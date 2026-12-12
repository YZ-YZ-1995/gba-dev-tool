"""Verify Champions source numbers without publishing or certifying mechanics."""

import csv
import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_gen9_pack", ROOT / "scripts/build_gen9_pack.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class ChampionsSourceTests(unittest.TestCase):
    def test_selects_only_explicit_champions_numeric_conditions(self):
        for expression, expected in (("35", 35),
                                     ("B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? 35 : 30", 35),
                                     ("B_UPDATED_MOVE_DATA == GEN_CHAMPIONS ? 80 : 70", 80)):
            with self.subTest(expression=expression):
                value, raw = builder.numeric(r"\.power\s*=\s*([^,\n]+)", ".power = " + expression)
                self.assertEqual(value, expected)
                self.assertEqual(raw, expression if "?" in expression else None)

    def test_unknown_conditions_cannot_silently_choose_a_fallback(self):
        for expression in ("B_UPDATED_MOVE_DATA >= GEN_9 ? 35 : 30",
                           "OTHER_FLAG ? 35 : 30",
                           "B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? UNKNOWN : 30",
                           "B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? 35 : (FLAG ? 20 : 30)"):
            with self.subTest(expression=expression):
                self.assertEqual(builder.numeric(r"\.power\s*=\s*([^,\n]+)", ".power = " + expression),
                                 (None, expression))

    def test_pinned_header_selects_all_seven_champions_numeric_revisions(self):
        pack, warnings = builder.build()
        self.assertFalse(warnings)
        self.assertEqual(pack["source"]["move_numeric_ruleset"], "GEN_CHAMPIONS")
        expected = {"spin_out": ("pp", 10), "triple_dive": ("power", 35),
                    "make_it_rain": ("accuracy", 95), "snowscape": ("pp", 5),
                    "hyper_drill": ("power", 120), "blood_moon": ("power", 130),
                    "syrup_bomb": ("accuracy", 90)}
        conditional = {row["key"]: row for row in pack["moves"] if row["conditional"]}
        self.assertEqual(set(conditional), set(expected))
        for key, (field, value) in expected.items():
            with self.subTest(key=key):
                row = conditional[key]
                self.assertEqual(row["fields"][field], value)
                self.assertEqual(row["source_value_selection"], {field: "GEN_CHAMPIONS"})
                self.assertIn("GEN_CHAMPIONS", row["conditional"][field])
        self.assertEqual(pack["scope"]["counts"]["moves"], 69)
        self.assertEqual(pack["scope"]["writable"]["moves"], 69)


class SpeciesSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack, cls.warnings = builder.build()
        cls.species = {row["key"]: row for row in cls.pack["species"]}
        cls.parsed = builder.parse_species((builder.SV / "src_data_pokemon_species_info_gen_9_families.h")
                                          .read_text(encoding="utf-8"))
        for relative in cls.pack["source"]["supplemental_species_paths"]:
            cls.parsed.update(builder.parse_species((builder.UPSTREAM / relative).read_text(encoding="utf-8")))

    def test_every_species_matches_its_exact_source_dex_and_independent_csv_stats(self):
        self.assertFalse(self.warnings)
        csv_path = ROOT / "references/sv-champions/data/01-pokemon.csv"
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 120)
        self.assertEqual(len({row["source_symbol"] for row in self.pack["species"]}), 120)
        for row in rows:
            key = builder.key_from_english(row["name_en"])
            actual = self.species[key]
            expected_dex = re.sub(r"[^A-Z0-9]+", "_", row["name_en"].upper()).strip("_")
            stats = [int(value) for value in row["base_stats_hp_atk_def_spa_spd_spe"].split("|")]
            with self.subTest(key=key):
                self.assertEqual(self.parsed[actual["source_symbol"]]["dex_symbol"], expected_dex)
                self.assertEqual(actual["national_dex"], int(row["national_dex_no"]))
                self.assertEqual(actual["fields"]["stats"], [stats[i] for i in (0, 1, 2, 5, 3, 4)])
                self.assertEqual(actual["status"], "writable")

    def test_cross_generation_evolutions_and_neighboring_ev_yield(self):
        expected = {"annihilape": "SPECIES_ANNIHILAPE", "clodsire": "SPECIES_CLODSIRE",
                    "farigiraf": "SPECIES_FARIGIRAF", "dudunsparce": "SPECIES_DUDUNSPARCE_TWO_SEGMENT",
                    "kingambit": "SPECIES_KINGAMBIT", "dipplin": "SPECIES_DIPPLIN",
                    "archaludon": "SPECIES_ARCHALUDON", "hydrapple": "SPECIES_HYDRAPPLE"}
        for key, symbol in expected.items():
            with self.subTest(key=key):
                self.assertEqual(self.species[key]["source_symbol"], symbol)
        self.assertEqual(self.species["fezandipiti"]["fields"]["ev_yield"], 3 << 10)
        self.assertEqual(len(self.pack["provenance"]["supplemental_reference_files"]), 4)

    def test_missing_species_never_uses_an_unknown_dex_or_a_prefix_match(self):
        self.assertIsNone(builder._dex_symbol("Dudunsparce", {None: ["SPECIES_OGERPON_TEAL"]}))
        self.assertIsNone(builder._dex_symbol("Oger", {"OGERPON": ["SPECIES_OGERPON_TEAL"]}))
        with patch.object(builder, "parse_species", return_value={
                "SPECIES_OGERPON_TEAL": self.parsed["SPECIES_OGERPON_TEAL"]}):
            pack, warnings = builder.build()
        dudunsparce = next(row for row in pack["species"] if row["key"] == "dudunsparce")
        self.assertIsNone(dudunsparce["source_symbol"])
        self.assertIsNone(dudunsparce["fields"])
        self.assertEqual(dudunsparce["status"], "catalog")
        self.assertEqual(len(warnings), 119)

    def test_incomplete_species_fields_and_changed_sources_are_refused(self):
        incomplete = dict(self.parsed["SPECIES_OGERPON_TEAL"], catch_rate=None)
        with patch.object(builder, "parse_species", return_value={"SPECIES_OGERPON_TEAL": incomplete}):
            pack, _ = builder.build()
        ogerpon = next(row for row in pack["species"] if row["key"] == "ogerpon")
        self.assertEqual(ogerpon["status"], "catalog")
        self.assertIn("catch_rate", ogerpon["missing_fields"])
        with patch.object(builder, "sha256", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                builder.build()

    def test_macro_arguments_and_initializer_boundaries(self):
        source = '''
        [SPECIES_FIRST] = { .baseHP = 10, .evYield_HP = 2, .description = "}" /* } */ },
        #define OGERPON_SPECIES_INFO(type, ability) { .baseHP = 80, .types = MON_TYPES(TYPE_GRASS, type), .abilities = { ability, ABILITY_NONE }, .natDexNum = NATIONAL_DEX_OGERPON, .evYield_Attack = 3 }
        [SPECIES_OGERPON_WELLSPRING] = OGERPON_SPECIES_INFO(TYPE_WATER, ABILITY_WATER_ABSORB),
        [SPECIES_UNKNOWN] = UNSUPPORTED_MACRO()
        '''
        entries = builder.parse_entries(source, r"\[(SPECIES_[A-Z0-9_]+)\]\s*=\s*")
        self.assertNotIn("#define", entries["SPECIES_FIRST"])
        self.assertNotIn("[SPECIES_OGERPON_WELLSPRING]", entries["SPECIES_FIRST"])
        parsed = builder.parse_species(source)
        self.assertEqual(parsed["SPECIES_FIRST"]["ev"], {"HP": 2})
        self.assertEqual(parsed["SPECIES_OGERPON_WELLSPRING"]["types"], ["GRASS", "WATER"])
        self.assertEqual(parsed["SPECIES_OGERPON_WELLSPRING"]["abilities"],
                         ["ABILITY_WATER_ABSORB", "ABILITY_NONE"])
        self.assertEqual(parsed["SPECIES_OGERPON_WELLSPRING"]["dex_symbol"], "OGERPON")
        self.assertIsNone(parsed["SPECIES_UNKNOWN"]["hp"])
        self.assertIsNone(parsed["SPECIES_UNKNOWN"]["dex_symbol"])


class ChampionsSupplementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.supplement = json.loads((ROOT / "references/sv-champions/champions-primary-supplement.json")
                                    .read_text(encoding="utf-8"))

    def test_official_versions_and_availability_claims_keep_their_evidence_level(self):
        data = self.supplement
        self.assertEqual(data["latest_official_version"], "1.2.2")
        versions = {row["version"]: row["released"] for row in data["official_update_history"]}
        self.assertEqual(versions["1.1.4"], "2026-07-08")
        self.assertEqual(versions["1.1.5"], "2026-08-05")
        self.assertEqual(versions["1.2.2"], "2026-10-07")
        self.assertFalse(data["exhaustive"])
        official = {row["id"] for row in data["sources"] if row["kind"] == "official"}
        for row in data["official_mega_evidence_upgrades"] + data["official_item_evidence"]:
            self.assertTrue(set(row["source_ids"]) <= official)
            self.assertIsNone(row.get("first_available_date"))
        mc_additions = {row["key"] for row in data["official_mega_evidence_upgrades"]
                        if row["evidence_kind"] == "official_explicit_M-C_addition"}
        self.assertEqual(mc_additions, {"absol-mega-z", "salamence-mega", "garchomp-mega-z",
                                       "lucario-mega-z", "golisopod-mega", "baxcalibur-mega"})

    def test_move_diff_matches_pinned_source_and_preserves_non_numeric_changes(self):
        data = self.supplement
        source = ROOT / "references/scarlet-violet/src_data_moves_info.h"
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),
                         data["local_source_files"]["references/scarlet-violet/src_data_moves_info.h"]["sha256"])
        lines = source.read_text(encoding="utf-8").splitlines()
        moves = {row["key"]: row for row in data["pinned_move_revisions"]}
        self.assertEqual(len(moves), 56)
        conditions = [condition for move in moves.values() for condition in move["source_conditions"]]
        self.assertEqual(len(conditions), 61)
        for condition in conditions:
            self.assertEqual(lines[condition["line"] - 1].strip(), condition["expression"])
        self.assertEqual(moves["slash"]["structured_changes"][0]["champions"], 80)
        self.assertEqual(moves["crabhammer"]["structured_changes"][0]["champions"], 95)
        self.assertIsNone(moves["freeze_dry"]["structured_changes"][0]["champions"])
        self.assertEqual(moves["growth"]["structured_changes"][0]["champions"], "TYPE_GRASS")
        self.assertTrue(moves["dragon_claw"]["structured_changes"][0]["champions"])
        self.assertTrue(all(row["ue55_id"] is None and row["integration_status"] == "source_evidence_only"
                            for row in moves.values()))

    def test_official_ability_rule_does_not_certify_an_unimplemented_engine_effect(self):
        data = self.supplement
        abilities = {row["key"]: row for row in data["new_ability_rules"]}
        self.assertEqual(len(abilities), 7)
        self.assertTrue(abilities["aura_guard"]["official_rule_confirmed"])
        self.assertEqual(abilities["aura_guard"]["runtime_references"], [])
        self.assertFalse(abilities["aura_guard"]["ue55_native_implemented"])
        conflicts = {row.get("legacy_record"): row for row in data["unconfirmed_or_contradicted_legacy_claims"]}
        self.assertEqual(conflicts["CHG-014"]["status"], "contradicted_by_pinned_move_target")
        self.assertEqual(len(data["pinned_runtime_champions_conditions"]), 30)


if __name__ == "__main__":
    unittest.main()
