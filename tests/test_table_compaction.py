"""Real-source compaction without an approved tail arena."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.table_compaction import OwnedTableCompaction


class TableCompactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path()
        if cls.source is None:
            raise unittest.SkipTest("Verified UE55 source is unavailable")

    def project(self):
        temporary = tempfile.TemporaryDirectory(prefix="gba-owned-compaction-")
        self.addCleanup(temporary.cleanup)
        return Project.create(self.source, Path(temporary.name) / "project")

    def test_unowned_source_never_becomes_space_and_failure_is_read_only(self):
        project = self.project()
        before, regions = project.rom.data, project.rom.regions.copy()
        plan = OwnedTableCompaction(project).prepare(57600)
        self.assertFalse(plan["possible"])
        self.assertEqual(plan["new_source_authorizations"], 0)
        with self.assertRaises(RomError):
            OwnedTableCompaction(project).compact(57600)
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.regions, regions)
        self.assertEqual(project.rom.allocations, [])
        self.assertEqual(project.rom.history, [])

    def test_unknown_reference_keeps_existing_edits_and_rejects_growth(self):
        project = self.project()
        project.adapter.update_record("species", 1, {"name": "保留原种"})
        project.adapter.update_record("items", 1, {"price": 321})
        before = project.rom.data
        history = project.rom.history.copy()
        with self.assertRaisesRegex(RomError, "unclassified reference"):
            capacity.apply(project, {"species": 2, "abilities": 1})
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.history, history)
        self.assertEqual(project.adapter.get_record("species", 1)["name"], "保留原种")
        self.assertEqual(project.adapter.get_record("items", 1)["price"], 321)

    def test_non_space_allocator_errors_do_not_compact(self):
        project = self.project()
        with patch.object(project.rom, "allocate", side_effect=RomError("Allocation permission differs")), \
                patch.object(OwnedTableCompaction, "compact") as compact:
            with self.assertRaisesRegex(RomError, "Allocation permission differs"):
                OwnedTableCompaction(project).allocate(1024)
            compact.assert_not_called()

    def test_compaction_failure_rolls_back_bootstrap_and_all_growth(self):
        project = self.project()
        before = project.rom.data
        regions, free_ranges = project.rom.regions.copy(), project.rom.free_ranges.copy()
        with self.assertRaisesRegex(RomError, "unclassified reference"):
            capacity.apply(project, {"species": 2, "abilities": 1})
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.regions, regions)
        self.assertEqual(project.rom.free_ranges, free_ranges)
        self.assertEqual(project.rom.allocations, [])
        self.assertEqual(project.rom.recycled_ranges, [])
        self.assertEqual(project.rom.history, [])
        self.assertEqual(capacity.current_counts(project.rom), dict.fromkeys(capacity.CATEGORIES, 0))

    def test_complete_content_growth_refuses_unclassified_references_atomically(self):
        project = self.project()
        before = project.rom.data
        with self.assertRaisesRegex(RomError, "unclassified reference"):
            capacity.apply(project, {"species": 120, "moves": 69, "abilities": 47, "items": 388})
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, [])
        self.assertEqual(project.rom.recycled_ranges, [])
        self.assertEqual(project.rom.history, [])


if __name__ == "__main__":
    unittest.main()
