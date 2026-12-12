"""Complete payload ownership, edited aliases, and transactional replay."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool.learnset_recovery import BANK
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.table_compaction import OwnedTableCompaction
from gba_tool import capacity


class LearnsetRecoveryTests(unittest.TestCase):
    def project(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified source is unavailable")
        temporary = tempfile.TemporaryDirectory(prefix="gba-learnset-recovery-")
        self.addCleanup(temporary.cleanup)
        project = Project.create(source, Path(temporary.name) / "project")
        project.space_recovery.activate()
        return project

    def lists(self, project):
        return [project.adapter.get_record("level_up", species)["moves"] for species in range(1200)]

    def test_complete_lists_edits_shared_alias_and_replay(self):
        project = self.project()
        manager = project.space_recovery.learnsets
        plan = manager.prepare()
        self.assertEqual(sum(b - a for a, b in plan["payloads"]), BANK[1] - BANK[0])
        rows = project.adapter.get_record("level_up", 547)["moves"][:3]
        self.assertEqual(len(rows), 3)
        rows[0] = {**rows[0], "move": 2 if rows[0]["move"] != 2 else 3}
        project.adapter.update_record("level_up", 547, {"moves": rows})
        table = project.adapter.species_offset("level_up")
        project.rom.write_pointer(table + 548 * 4, project.rom.pointer(table + 547 * 4))
        self.assertEqual([row for row in project.validate() if row["severity"] == "error"], [])
        before = project.rom.data
        before_lists = self.lists(project)
        snapshots = {a: project.rom.read(a, b - a) for a, b in plan["payloads"]}
        manager.apply()
        self.assertEqual(self.lists(project), before_lists)
        for species, (start, end) in project.adapter._level_source.items():
            if BANK[0] <= start < BANK[1] and species not in (547, 548):
                current = project.rom.pointer(table + species * 4)
                self.assertEqual(project.rom.read(current, end - start), snapshots[start])
        self.assertEqual(project.rom.pointer(table + 548 * 4), project.rom.pointer(table + 547 * 4))
        self.assertEqual(project.space_recovery.validate(), [])
        self.assertEqual([row for row in project.validate() if row["severity"] == "error"], [])
        after = project.rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, after)
        self.assertEqual(self.lists(reopened), before_lists)
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, before)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, after)

    def test_user_resource_alias_refuses_without_mutation(self):
        project = self.project()
        source = project.resources._pointer_at(879, "back_sprite")
        alias = project.resources._pointer_at(878, "back_sprite")
        project.rom.write_pointer(alias, project.rom.pointer(source))
        before = project.rom.data
        allocations = project.rom.allocations.copy()
        with self.assertRaisesRegex(RomError, "unreviewed live reference"):
            project.space_recovery.learnsets.apply()
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)

    def test_failure_after_copy_rolls_back_allocations_and_recycling(self):
        project = self.project()
        before = project.rom.data
        allocations, recycled = project.rom.allocations.copy(), project.rom.recycled_ranges.copy()
        original = project.rom.write
        cells = set(project.space_recovery.learnsets.level_cells())

        def write(at, data, *args, **kwargs):
            if at in cells and len(data) == 4:
                raise RomError("Injected failure after learnset copies")
            return original(at, data, *args, **kwargs)

        with patch.object(project.rom, "write", write):
            with self.assertRaisesRegex(RomError, "Injected failure"):
                project.space_recovery.learnsets.apply()
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)
        self.assertEqual(project.rom.recycled_ranges, recycled)

    def test_failed_table_retry_rolls_back_completed_bank_recovery(self):
        project = self.project()
        capacity.apply(project, {"species": 1})
        before = project.rom.data
        allocations, recycled = project.rom.allocations.copy(), project.rom.recycled_ranges.copy()
        manager = project.space_recovery.learnsets
        with patch.object(manager, "apply", wraps=manager.apply) as apply:
            with self.assertRaisesRegex(RomError, "cannot satisfy allocation"):
                OwnedTableCompaction(project).allocate(0x2000000)
            apply.assert_called_once()
        self.assertFalse(manager.active)
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)
        self.assertEqual(project.rom.recycled_ranges, recycled)


if __name__ == "__main__":
    unittest.main()
