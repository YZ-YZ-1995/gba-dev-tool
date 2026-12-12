import copy
import hashlib
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.analysis import analyze_expansion, audit_pointer_targets, free_space_candidates
from gba_tool.rom import GBA_BASE, RomError, RomImage


class AnalysisTests(unittest.TestCase):
    def make_rom(self):
        data = bytearray(0x1000)
        for at, target in ((0, 0x200), (9, 0x200), (0xFFC, 0x200), (0x104, 0x240), (0x108, 0x201)):
            struct.pack_into("<I", data, at, GBA_BASE + target)
        rom = RomImage(data)
        rom.authorize(0x100, 0x110, "pointer table")
        rom.authorize(0x200, 0x220, "stats")
        adapter = SimpleNamespace(rom=rom, id="synthetic-test", species_count=4, move_count=2,
                                  tables={"species": {"offset": 0x200, "count": 4, "stride": 8},
                                          "levels": {"offset": 0x240, "count": 4, "stride": 0}})
        return rom, adapter

    def test_exact_references_include_unaligned_and_end_boundary(self):
        rom, adapter = self.make_rom()
        report = analyze_expansion(rom, adapter)
        row = report["tables"][0]
        self.assertEqual(row["reference_count"], 3)
        self.assertEqual([ref["offset"] for ref in row["references"]], [0, 9, 0xFFC])
        self.assertEqual([ref["word_aligned"] for ref in row["references"]], [True, False, True])
        self.assertEqual((row["start"], row["end"], row["count"]), (0x200, 0x220, 4))
        self.assertIsNone(report["tables"][1]["end"])
        self.assertFalse(report["expansion_ready"])
        self.assertFalse(report["scan"]["code_references_verified"])
        self.assertEqual(report["counts"], {"species": 4, "moves": 2})

    def test_source_and_working_references_are_separate_and_read_only(self):
        rom, adapter = self.make_rom()
        rom.write_pointer(0x104, 0x200)
        before = copy.deepcopy((rom.regions, rom.free_ranges, rom.allocations, rom.history, rom.future))
        original_data = rom.data
        report = analyze_expansion(rom, adapter)
        self.assertEqual(report["tables"][0]["source_reference_offsets"], [0, 9, 0xFFC])
        self.assertEqual(report["tables"][0]["reference_count"], 4)
        ref = next(row for row in report["tables"][0]["references"] if row["offset"] == 0x104)
        self.assertEqual(ref["location_kind"], "registered_data")
        self.assertEqual(ref["region_labels"], ["pointer table"])
        self.assertEqual(rom.data, original_data)
        self.assertEqual((rom.regions, rom.free_ranges, rom.allocations, rom.history, rom.future), before)

    def test_resource_definitions_require_matching_fingerprint(self):
        rom, adapter = self.make_rom()
        adapter.id = "ultimate-emerald-55"
        self.assertFalse(any(row["kind"] == "resource_table" for row in analyze_expansion(rom, adapter)["tables"]))
        rom.authorize(0x300, 0x310, "UE55 species names")
        with patch("gba_tool.resource_manager.VERIFIED_SHA256", hashlib.sha256(rom.source).hexdigest()), \
                patch("gba_tool.resource_manager.SPECIES_COUNT", 4), \
                patch("gba_tool.resource_manager.TABLES", {"icon": {"offset": 0x340, "stride": 4}}):
            report = analyze_expansion(rom, adapter)
        icon = next(row for row in report["tables"] if row["name"] == "icon")
        self.assertEqual((icon["start"], icon["end"], icon["count"]), (0x340, 0x350, 4))
        self.assertTrue(any(row["name"] == "UE55 species names" for row in report["tables"]))

    def test_audit_pointer_target_statuses_and_bounds(self):
        data = bytearray(0x200)
        for at, value in ((0, 0), (5, GBA_BASE + 0x1FF), (12, GBA_BASE + 0x200),
                          (20, 0x02000000), (0x1FC, GBA_BASE)):
            struct.pack_into("<I", data, at, value)
        rom = RomImage(data)
        rom.authorize(0x1F0, 0x200, "end of ROM")
        rows = audit_pointer_targets(rom, [0, 5, 12, 20, 0x1FC])
        self.assertEqual([row["status"] for row in rows], ["null", "rom", "outside_rom", "not_rom_pointer", "rom"])
        self.assertEqual(rows[1]["target"], 0x1FF)
        self.assertEqual(rows[1]["target_region_labels"], ["end of ROM"])
        self.assertEqual(rows[-1]["target"], 0)
        self.assertFalse(rows[1]["word_aligned"])
        for invalid in ([-1], [0x1FD], [True], [1.0], "0"):
            with self.subTest(invalid=invalid), self.assertRaises(RomError):
                audit_pointer_targets(rom, invalid)

    def test_foreign_adapter_rejected(self):
        rom, adapter = self.make_rom()
        adapter.rom = RomImage(rom.source)
        with self.assertRaises(RomError):
            analyze_expansion(rom, adapter)

    def test_invalid_table_metadata_rejected(self):
        rom, adapter = self.make_rom()
        for table in ({"offset": 0x200, "count": -1, "stride": 4},
                      {"offset": 0x200, "count": "4", "stride": 8},
                      {"offset": 0xFFF, "count": 1, "stride": 4}):
            adapter.tables = {"invalid": table}
            with self.subTest(table=table), self.assertRaises(RomError):
                analyze_expansion(rom, adapter)


class CandidateTests(unittest.TestCase):
    def test_candidates_exclude_header_regions_allocations_approved_arenas(self):
        data = bytearray(b"\xff" * 0x1000)
        for at, target in ((0, 0xC0), (9, 0x1FF), (19, 0x200), (29, 0x300), (39, 0xFFF), (49, 0x1000)):
            struct.pack_into("<I", data, at, GBA_BASE + target)
        rom = RomImage(data)
        rom.authorize(0x200, 0x300, "known table")
        rom.add_free_range(0x400, 0x500)
        rom.add_free_range(0x600, 0x700)
        rom.allocate(0x100)
        before = copy.deepcopy((rom.regions, rom.free_ranges, rom.allocations, rom.history))
        rows = free_space_candidates(rom, 64)
        self.assertEqual([(row["start"], row["end"]) for row in rows],
                         [(0xC0, 0x200), (0x300, 0x400), (0x500, 0x600), (0x700, 0x1000)])
        self.assertEqual([row["pointer_hits"] for row in rows], [2, 1, 0, 1])
        self.assertTrue(all(row["size"] == row["end"] - row["start"] and row["fill"] == 255
                            and row["approved"] is False for row in rows))
        self.assertEqual((rom.regions, rom.free_ranges, rom.allocations, rom.history), before)
        self.assertEqual(rom.data, rom.source)

    def test_candidate_must_be_ff_in_source_and_current(self):
        data = bytearray(b"\xff" * 0x600)
        data[0x280:0x300] = bytes(0x80)
        rom = RomImage(data)
        # Simulate a working image independently of permissions to exercise both snapshots.
        working = bytearray(data)
        working[0x280:0x300] = b"\xff" * 0x80
        working[0x400:0x480] = bytes(0x80)
        rom._snapshot = bytes(working)
        rows = free_space_candidates(rom, 0x80)
        self.assertEqual([(row["start"], row["end"]) for row in rows],
                         [(0xC0, 0x280), (0x300, 0x400), (0x480, 0x600)])

    def test_minimum_and_malformed_ranges_rejected(self):
        rom = RomImage(b"\xff" * 0x200)
        for invalid in (0, -1, True, 1.5, "256"):
            with self.subTest(invalid=invalid), self.assertRaises(RomError):
                free_space_candidates(rom, invalid)
        self.assertEqual(free_space_candidates(rom, 0x1000), [])
        for invalid in ((-1, 0x100), (0x200, 0x201), (0x100, 0x100), (True, 0x100)):
            rom.allocations = [invalid]
            with self.subTest(invalid=invalid), self.assertRaises(RomError):
                free_space_candidates(rom, 16)

    def test_exact_minimum_and_adjacent_blocked_ranges(self):
        rom = RomImage(b"\xff" * 0x400)
        rom.authorize(0x100, 0x180, "first")
        rom.authorize(0x180, 0x200, "second")
        rows = free_space_candidates(rom, 0x40)
        self.assertEqual([(row["start"], row["end"]) for row in rows], [(0xC0, 0x100), (0x200, 0x400)])

    def test_explicit_exclusions_protect_unregistered_resource_payloads(self):
        rom = RomImage(b"\xff" * 0x400)
        rows = free_space_candidates(rom, 0x40, excluded_ranges=[[0x100, 0x200], (0x180, 0x240)])
        self.assertEqual([(row["start"], row["end"]) for row in rows], [(0xC0, 0x100), (0x240, 0x400)])
        for invalid in (None, [(1, 2, 3)], [(-1, 4)], [(0x100, 0x500)], [(1, True)]):
            with self.subTest(invalid=invalid), self.assertRaises(RomError):
                free_space_candidates(rom, excluded_ranges=invalid)


if __name__ == "__main__":
    unittest.main()
