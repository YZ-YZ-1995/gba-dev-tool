"""Reviewable encounter planning against the real source layout."""

import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from import_assembled_encounters import plan
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.species_native_limits import SpeciesNativeLimits
from gba_tool.wild_encounters import WildEncounters


@unittest.skipUnless(verified_rom_path(), "verified local ROM unavailable")
class AssembledEncounterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom = RomImage(verified_rom_path().read_bytes())
        SpeciesNativeLimits(rom).apply(120)
        adapter = SimpleNamespace(id="ultimate-emerald-55", rom=rom, species_count=1320,
                                  get_record=lambda table, number: {"name": f"species-{number}"})
        cls.project = SimpleNamespace(rom=rom, adapter=adapter,
                                      wild_encounters=WildEncounters(rom, adapter))
        cls.digest = hashlib.sha256(rom.data).hexdigest()
        actual = {f"SPECIES_{number}": number for number in range(1200, 1320)}
        cls.learning = {"format": "ue56-full-learning-development-1", "actual_species": actual,
                        "input_working_sha256": "evolution", "output_working_sha256": cls.digest,
                        "source_commit": "pinned", "installed": {"species": [
                            {"source_symbol": symbol, "actual_id": number, "name": f"species-{number}"}
                            for symbol, number in actual.items()]}}
        cls.evolution = {"applied": True, "working_sha256_after": "evolution", "actual_species": actual}

    def test_120_named_candidates_and_probability_differences_are_read_only(self):
        before = self.project.rom.data
        result = plan(self.project, self.learning, self.evolution, self.digest)
        self.assertEqual(result["needed"], 120)
        self.assertEqual(result["available_duplicate_slots"], 211)
        self.assertGreater(len(result["species_probability_changes"]), 17)
        self.assertEqual(len({row["payload"] for row in result["placements"][:3]}), 3)
        self.assertEqual(result["placements"][0]["map_sections"][0]["section_name"], "送神火山")
        self.assertEqual(result["placements"][0]["standard_selector_weight_percent"], 1)
        for table in result["species_probability_changes"]:
            removed = sum(row["standard_selector_weight_percent"] for row in result["placements"]
                          if row["payload"] == table["payload"])
            self.assertEqual(sum(row["before_percent"] for row in table["original_species_weights"]), 100)
            self.assertEqual(sum(row["after_percent"] for row in table["original_species_weights"]), 100 - removed)
            self.assertTrue(all(row["after_percent"] > 0 for row in table["original_species_weights"]))
        self.assertFalse(result["map_reachability_verified"])
        self.assertEqual(self.project.rom.data, before)

    def test_stale_hash_and_mismatched_evolution_mapping_are_rejected(self):
        with self.assertRaisesRegex(RomError, "working hash"):
            plan(self.project, self.learning, self.evolution, "stale")
        with self.assertRaisesRegex(RomError, "reports must agree"):
            plan(self.project, self.learning, {**self.evolution, "actual_species": {}}, self.digest)

    def test_changed_live_selector_is_rejected(self):
        read = self.project.rom.read
        def changed(at, size):
            return bytes(size) if at == 0xB4AC8 else read(at, size)
        with patch.object(self.project.rom, "read", side_effect=changed):
            with self.assertRaisesRegex(RomError, "slot selector differs"):
                plan(self.project, self.learning, self.evolution, self.digest)

    def test_art_report_requires_matching_species_and_verified_project_chain(self):
        art = {"source_working_sha256": self.digest, "output_working_sha256": self.digest,
               "actual_species": self.learning["actual_species"], "source_project_unchanged": True,
               "save_reopen_byte_identical": True}
        self.assertEqual(plan(self.project, self.learning, self.evolution, self.digest, art)["needed"], 120)
        with self.assertRaisesRegex(RomError, "art project chain"):
            plan(self.project, self.learning, self.evolution, self.digest,
                 {**art, "actual_species": {}})


if __name__ == "__main__":
    unittest.main()
