import hashlib
from pathlib import Path
import tempfile
import unittest

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.space_recovery import BOOTSTRAP, SourceSpaceRecovery


ROOT = Path(__file__).resolve().parents[1]
SOURCE = verified_rom_path()


@unittest.skipUnless(SOURCE is not None, "Verified local source ROM required")
class SourceSpaceRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_bytes()

    def fixture(self, directory=None):
        project = Project(directory or ROOT / "artifacts" / "unused-recovery-test", RomImage(self.source), SOURCE)
        recovery = SourceSpaceRecovery(project.rom, project.adapter, project.resources)
        project.space_recovery = project.adapter.space_recovery = recovery
        return project, recovery

    def test_real_source_recovery_preserves_every_asset_and_undo(self):
        project, recovery = self.fixture()
        rom = project.rom
        before = rom.data
        regions = rom.regions.copy()
        plan = recovery.prepare()
        self.assertEqual(rom.data, before)
        self.assertEqual(rom.regions, regions)
        self.assertEqual(plan["allocation_bytes"], 48128)
        self.assertEqual((len(plan["duplicates"]), len(plan["copies"])), (44, 46))
        self.assertEqual(rom.free_ranges, [])
        recovery.activate()
        self.assertTrue(recovery.active)
        self.assertEqual(recovery.validate(), [])
        self.assertEqual([issue for issue in rom.validate() if issue["severity"] == "error"], [])
        self.assertEqual(rom.read(BOOTSTRAP[0], BOOTSTRAP[1] - BOOTSTRAP[0]), b"\xff" * 48128)
        for kind in ("front_sprite", "back_sprite", "normal_palette", "shiny_palette", "icon"):
            for species in range(1200):
                if species == 1199 and kind != "icon":
                    continue
                with self.subTest(kind=kind, species=species):
                    self.assertEqual(project.resources._asset(species, kind)["data"],
                                     project.resources._asset(species, kind, source=True)["data"])
        working = rom.data
        history = len(rom.history)
        recovery.activate()
        self.assertEqual(len(rom.history), history)
        rom.undo()
        self.assertFalse(recovery.active)
        self.assertEqual(rom.data, before)
        self.assertEqual(rom.recycled_ranges, [])
        self.assertEqual(rom.allocations, [])
        rom.redo()
        self.assertEqual(rom.data, working)
        self.assertEqual(recovery.validate(), [])

    def test_current_donor_changes_and_user_aliases_are_not_overwritten(self):
        project, recovery = self.fixture()
        donor = recovery.prepare()["duplicates"][0]["donor"]
        recovery._authorize(donor, donor + 1)
        project.rom.write(donor, bytes([project.rom.read(donor, 1)[0] ^ 1]))
        before = project.rom.data
        with self.assertRaisesRegex(RomError, "模板已被编辑"):
            recovery.activate()
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.recycled_ranges, [])
        project.rom.undo()
        asset = project.resources._asset(507, "icon", source=True)
        at = project.resources._pointer_at(10, "icon")
        project.rom.write_pointer(at, asset["offset"])
        before = project.rom.data
        with self.assertRaisesRegex(RomError, "共享资源引用"):
            recovery.activate()
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.recycled_ranges, [])

    def test_retires_only_reviewed_owners_and_requires_active_relocation(self):
        project, recovery = self.fixture()
        recovery.authorize_owned()
        with self.assertRaisesRegex(RomError, "reviewed source owner"):
            recovery.retire_tables([(0x1000, 0x2000)])
        # An owned table is not an allocatable pool until its native references
        # have actually been relocated by its addition manager.
        recovery.retire_tables([(0x17A0000, 0x17A0000 + 1200 * 6)])
        self.assertTrue(recovery.validate())
        project.rom.undo()
        self.assertEqual(recovery.validate(), [])

    def test_item_records_are_not_reclaimable_until_the_table_is_relocated(self):
        from gba_tool.item_addition import ITEM_TABLE, ICON_TABLE
        project, recovery = self.fixture()
        recovery.authorize_owned()
        with self.assertRaisesRegex(RomError, "item table still active"):
            with project.rom.transaction("Invalid early item retirement"):
                recovery.retire_tables([(ITEM_TABLE, ICON_TABLE)])
                if recovery.validate():
                    raise RomError("item table still active")
        self.assertEqual(project.rom.data, project.rom.source)
        self.assertEqual(project.rom.recycled_ranges, [])

    def test_save_reopen_and_persistent_undo_use_no_guessed_free_space(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(SOURCE, Path(directory) / "project")
            if getattr(project, "space_recovery", None) is None:
                project.space_recovery = project.adapter.space_recovery = SourceSpaceRecovery(
                    project.rom, project.adapter, project.resources)
            project.space_recovery.activate()
            working = hashlib.sha256(project.rom.data).hexdigest()
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(hashlib.sha256(reopened.rom.data).hexdigest(), working)
            self.assertEqual(reopened.rom.free_ranges, [])
            self.assertEqual(reopened.space_recovery.validate(), [])
            reopened.rom.undo()
            self.assertEqual(reopened.rom.data, self.source)


if __name__ == "__main__":
    unittest.main()
