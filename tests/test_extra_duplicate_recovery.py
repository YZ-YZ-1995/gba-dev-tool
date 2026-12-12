"""Exact image preservation, reference guards and persistent extra recovery."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.extra_duplicate_recovery import DONOR, SIZE, VICTIMS
from gba_tool import capacity


class ExtraDuplicateRecoveryTests(unittest.TestCase):
    def project(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified source is unavailable")
        temporary = tempfile.TemporaryDirectory(prefix="gba-extra-duplicates-")
        self.addCleanup(temporary.cleanup)
        return Project.create(source, Path(temporary.name) / "project")

    def resources(self, project):
        result = []
        for kind in ("front_sprite", "back_sprite", "normal_palette", "shiny_palette", "icon"):
            for species in range(1200):
                try:
                    asset = project.resources._asset(species, kind)
                    result.append((hashlib.sha256(asset["data"]).digest(),
                                   hashlib.sha256(asset["decoded"]).digest()))
                except ValueError as error:
                    result.append(str(error))
        return result

    def errors(self, project):
        return [issue for issue in project.validate() if issue["severity"] == "error"]

    def test_all_6000_resources_fit_replay_and_undo(self):
        project = self.project()
        manager, rom = project.space_recovery.extra_duplicates, project.rom
        before = rom.data
        before_regions = rom.regions.copy()
        plan = manager.prepare()
        self.assertEqual(plan["bytes"], 1622)
        self.assertEqual(rom.data, before)
        self.assertEqual(rom.regions, before_regions)
        resources = self.resources(project)
        self.assertFalse(manager.active)
        with rom.transaction("Use only the extra reviewed duplicate space"):
            manager.apply()
            for _, start, _ in VICTIMS:
                target = rom.allocate(808, at=start)
                rom.write(target, b"\xA3" * 808)
        self.assertTrue(manager.active)
        self.assertEqual(self.resources(project), resources)
        self.assertEqual(rom.read(DONOR, SIZE), rom.source[DONOR:DONOR + SIZE])
        self.assertEqual(self.errors(project), [])
        after = rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, after)
        self.assertEqual(self.resources(reopened), resources)
        self.assertEqual(self.errors(reopened), [])
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, before)
        self.assertFalse(reopened.space_recovery.extra_duplicates.active)
        self.assertEqual(self.errors(reopened), [])
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, after)
        self.assertTrue(reopened.space_recovery.extra_duplicates.active)
        self.assertEqual(self.errors(reopened), [])

    def test_new_resource_alias_refuses_without_mutation(self):
        project = self.project()
        # The original stream has a legacy final-token overrun, so the general
        # art-copy writer deliberately refuses it. This existing writable table
        # cell can still form a byte-identical, journaled native alias.
        project.rom.write_pointer(project.resources._pointer_at(1053, "back_sprite"),
                                  project.rom.pointer(project.resources._pointer_at(1054, "back_sprite")))
        self.assertEqual(self.errors(project), [])
        before = project.rom.data
        with self.assertRaisesRegex(RomError, "unreviewed live reference"):
            project.space_recovery.extra_duplicates.apply()
        self.assertEqual(project.rom.data, before)
        self.assertFalse(project.space_recovery.extra_duplicates.active)

    def test_edited_victim_and_byte_origin_are_preserved(self):
        for species, kind, message in ((1054, "back_sprite", "image was edited"),
                                       (18, "front_sprite", "byte-origin image was edited")):
            with self.subTest(species=species):
                project = self.project()
                asset = project.resources._asset(species, kind)
                decoded = bytearray(asset["decoded"])
                decoded[0] ^= 1
                project.resources._replace(species, kind, bytes(decoded))
                before = project.rom.data
                with self.assertRaisesRegex(RomError, message):
                    project.space_recovery.extra_duplicates.apply()
                self.assertEqual(project.rom.data, before)
                self.assertFalse(project.space_recovery.extra_duplicates.active)

    def test_failure_after_first_recycle_rolls_back(self):
        project = self.project()
        rom = project.rom
        before = rom.data
        allocations, recycled, history = rom.allocations.copy(), rom.recycled_ranges.copy(), len(rom.history)
        recycle = rom.recycle
        calls = 0

        def fail_second(start, end):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RomError("injected second duplicate failure")
            return recycle(start, end)

        with patch.object(rom, "recycle", fail_second):
            with self.assertRaisesRegex(RomError, "injected second"):
                project.space_recovery.extra_duplicates.apply()
        self.assertEqual(rom.data, before)
        self.assertEqual(rom.allocations, allocations)
        self.assertEqual(rom.recycled_ranges, recycled)
        self.assertEqual(len(rom.history), history)
        self.assertEqual(self.errors(project), [])

    def test_after_species_table_relocation_and_saved_replay(self):
        project = self.project()
        capacity.apply(project, {"species": 1})
        table = project.adapter.species_offset("back")
        self.assertNotEqual(table, 0xF22FA0)
        before = project.rom.data
        project.space_recovery.extra_duplicates.apply()
        for species, _, _ in VICTIMS:
            self.assertEqual(project.rom.pointer(table + species * 8), DONOR)
        self.assertEqual(self.errors(project), [])
        after = project.rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, after)
        self.assertEqual(self.errors(reopened), [])
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, before)
        self.assertEqual(self.errors(reopened), [])
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, after)
        self.assertEqual(self.errors(reopened), [])


if __name__ == "__main__":
    unittest.main()
