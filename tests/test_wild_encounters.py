"""Native-layout encounter edits: preserve original species and rollback bytes."""

from collections import Counter
import struct
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.project import Project
from gba_tool import capacity
from gba_tool.species_native_limits import SpeciesNativeLimits
from gba_tool.wild_encounters import INTERIOR_REFERENCE_PAYLOADS, WildEncounters


ROM = verified_rom_path()


@unittest.skipUnless(ROM, "verified local ROM unavailable")
class WildEncounterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ROM.read_bytes()

    def manager(self, *, native_expanded=True):
        rom = RomImage(self.source)
        limits = SpeciesNativeLimits(rom)
        if native_expanded:
            limits.apply(120)
        adapter = SimpleNamespace(id="ultimate-emerald-55", rom=rom, species_count=1320)
        return WildEncounters(rom, adapter)

    def test_project_replays_encounter_edits_on_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(ROM, directory)
            capacity.apply(project, {"species": 1})
            self.assertEqual(project.wild_encounters.apply([1200])["written"], 1)
            project.save()
            reopened = Project.open(directory)
            self.assertEqual(reopened.wild_encounters.plan([1200])["already_present"], [1200])
            self.assertFalse([issue for issue in reopened.validate() if issue["severity"] == "error"])

    def test_inventory_classifies_shared_and_unclassified_payloads(self):
        manager = self.manager()
        self.assertEqual(dict(manager._kind_counts), {"land": 218, "water": 102, "fishing": 88, "rock": 9})
        self.assertEqual(len(manager._tables), 217)
        self.assertEqual(sum(row["eligible"] for row in manager._tables.values()), 121)
        self.assertEqual(sum(row["candidate_eligible"] for row in manager._tables.values()), 110)
        self.assertEqual(sum(len(row["maps"]) > 1 for row in manager._tables.values()), 1)
        self.assertEqual(manager.plan([1200])["available_duplicate_slots"], 211)
        self.assertEqual({row["payload"] for row in manager._tables.values()
                          if row["interior_reference_excluded"]}, INTERIOR_REFERENCE_PAYLOADS)
        self.assertTrue(all(not manager._tables[payload]["candidate_eligible"]
                            for payload in INTERIOR_REFERENCE_PAYLOADS))
        excluded = [row for row in manager._tables.values() if not row["eligible"]]
        self.assertTrue(excluded)
        self.assertTrue(all(row["unclassified_references"] for row in excluded))
        for row in excluded:
            with self.assertRaises(RomError):
                manager.rom.write(row["payload"] + 2, struct.pack("<H", 1200))

    def test_native_rate_bytes_above_100_are_preserved(self):
        manager = self.manager()
        # Only eight-byte info rows carry rates; the long entry is the header array.
        rates = {at: raw for at, raw in manager._metadata.items() if len(raw) == 8}
        high_rates = {at: raw for at, raw in rates.items() if raw[0] > 100}
        self.assertEqual(sorted(raw[0] for raw in high_rates.values()), [128] * 6 + [155, 170])
        manager.apply(list(range(1200, 1320)))
        self.assertTrue(all(manager.rom.read(at, 8) == raw for at, raw in rates.items()))
        self.assertEqual(manager.validate(), [])

    def test_120_ids_preserve_old_species_levels_and_support_atomic_undo_redo(self):
        manager = self.manager()
        before, history_count = manager.rom.data, len(manager.rom.history)
        baseline_issues = manager.rom.validate()
        result = manager.apply(list(range(1200, 1320)))
        self.assertEqual(result["written"], 120)
        self.assertEqual(len({row["offset"] for row in result["placements"]}), 120)
        self.assertEqual({row["species"] for row in result["placements"]}, set(range(1200, 1320)))
        self.assertFalse(result["map_reachability_verified"])
        self.assertFalse(result["capture_save_verified"])
        for row in manager._tables.values():
            original = {species for _, _, species in row["slots"]}
            self.assertLessEqual(original, set(manager._species(row)))
            for slot, (lo, hi, _) in enumerate(row["slots"]):
                self.assertEqual(manager.rom.read(row["payload"] + slot * 4, 2), bytes((lo, hi)))
        self.assertEqual(manager.validate(), [])
        self.assertEqual(manager.rom.validate(), baseline_issues)
        self.assertEqual(len(manager.rom.history), history_count + 1)
        after = manager.rom.data
        manager.rom.undo()
        self.assertEqual(manager.rom.data, before)
        manager.rom.redo()
        self.assertEqual(manager.rom.data, after)

    def test_repeated_calls_never_replace_previously_inserted_species(self):
        manager = self.manager()
        targets = list(range(1200, 1320))
        manager.apply(targets)
        before, history_count = manager.rom.data, len(manager.rom.history)
        self.assertEqual(manager.apply(targets)["written"], 0)
        self.assertEqual(manager.rom.data, before)
        self.assertEqual(len(manager.rom.history), history_count)
        present = {species for row in manager._tables.values() for species in manager._species(row)}
        extra = next(species for species in range(1, 1200) if species not in present and species != 412)
        manager.apply([extra])
        present = {species for row in manager._tables.values() for species in manager._species(row)}
        self.assertLessEqual(set(targets + [extra]), present)
        self.assertEqual(manager.validate(), [])

    def test_balanced_placements_apply_atomically_across_multiple_tables(self):
        manager = self.manager()
        targets = list(range(1200, 1320))
        planned = manager.plan(targets, balanced=True)
        self.assertGreater(len({row["payload"] for row in planned["placements"]}), 17)
        self.assertEqual(len({row["payload"] for row in planned["placements"][:3]}), 3)
        self.assertTrue(all(row["payload"] not in INTERIOR_REFERENCE_PAYLOADS
                            for row in planned["placements"]))
        before = manager.rom.data
        applied = manager.apply(targets, balanced=True)
        self.assertEqual(applied["placements"], planned["placements"])
        self.assertEqual(manager.validate(), [])
        manager.rom.undo()
        self.assertEqual(manager.rom.data, before)

    def test_legacy_interior_edit_warns_and_can_be_undone(self):
        manager = self.manager()
        row = next(manager._tables[payload] for payload in INTERIOR_REFERENCE_PAYLOADS
                   if len({species for _, _, species in manager._tables[payload]["slots"]}) < 12)
        counts = Counter(species for _, _, species in row["slots"])
        slot = next(i for i, (_, _, species) in enumerate(row["slots"]) if counts[species] > 1)
        with manager.rom.transaction("Legacy encounter edit"):
            manager.rom.write(row["payload"] + slot * 4 + 2, struct.pack("<H", 1200))
        issues = manager.validate()
        self.assertEqual([issue["severity"] for issue in issues], ["warning"])
        self.assertIn("undo", issues[0]["message"])
        with self.assertRaisesRegex(RomError, "Legacy encounter edit"):
            manager.plan([1201])
        manager.rom.undo()
        self.assertEqual(manager.validate(), [])

    def test_input_bounds_and_unexpanded_native_limit_are_refused_without_writes(self):
        manager = self.manager()
        before = manager.rom.data
        for selection in ([True], [0], [412], [1320], [65536], [1200, 1200], []):
            with self.subTest(selection=selection), self.assertRaises(RomError):
                manager.apply(selection)
        self.assertEqual(manager.rom.data, before)
        unexpanded = self.manager(native_expanded=False)
        with self.assertRaisesRegex(RomError, "native maximum 1200"):
            unexpanded.apply([1201])
        manager.adapter.species_count = 1201
        with self.assertRaisesRegex(RomError, "native maximum 1200"):
            manager.apply([1201])

    def test_mid_write_failure_rolls_back_the_whole_batch(self):
        manager = self.manager()
        before, history_count = manager.rom.data, len(manager.rom.history)
        original_write, calls = manager.rom.write, []
        def fail_second(offset, data, label="Edit ROM"):
            calls.append(offset)
            if len(calls) == 2:
                raise RomError("injected write failure")
            return original_write(offset, data, label)
        with patch.object(manager.rom, "write", side_effect=fail_second):
            with self.assertRaisesRegex(RomError, "injected"):
                manager.apply([1200, 1201])
        self.assertEqual(manager.rom.data, before)
        self.assertEqual(len(manager.rom.history), history_count)
        self.assertEqual(manager.validate(), [])

    def test_insufficient_duplicate_slots_and_removal_of_original_species_are_refused(self):
        manager = self.manager()
        one = next(row for row in manager._tables.values() if row["eligible"]
                   and 12 - len({species for _, _, species in row["slots"]}) == 1)
        manager._tables = {one["payload"]: one}
        before = manager.rom.data
        with self.assertRaisesRegex(RomError, "Insufficient"):
            manager.apply([1200, 1201])
        self.assertEqual(manager.rom.data, before)
        species_counts = Counter(species for _, _, species in one["slots"])
        slot = next(i for i, (_, _, species) in enumerate(one["slots"]) if species_counts[species] == 1)
        manager.rom.write(one["payload"] + slot * 4 + 2, struct.pack("<H", 1200))
        with self.assertRaisesRegex(RomError, "removed an original"):
            manager.apply([1201])

    def test_levels_and_headers_have_no_write_authorization(self):
        manager = self.manager()
        row = next(row for row in manager._tables.values() if row["eligible"])
        with self.assertRaises(RomError):
            manager.rom.write(row["payload"], b"\x01\x01")
        with self.assertRaises(RomError):
            manager.rom.write(0xE17D50, b"\x01")
        bad = SimpleNamespace(id="ultimate-emerald-55", rom=RomImage(bytes(192)), species_count=1320)
        with self.assertRaisesRegex(RomError, "verified UE55"):
            WildEncounters(bad.rom, bad)


if __name__ == "__main__":
    unittest.main()
