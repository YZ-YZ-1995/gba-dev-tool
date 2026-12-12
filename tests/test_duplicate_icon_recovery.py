"""Duplicate icon recovery must preserve assets and reject new aliases."""
import tempfile
from pathlib import Path
import unittest

from gba_tool.duplicate_icon_recovery import VICTIM
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path


class DuplicateIconRecoveryTest(unittest.TestCase):
    def test_rejects_live_alias_then_recovers_and_undoes(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        with tempfile.TemporaryDirectory(prefix='duplicate-icon-test-') as temp:
            project = Project.create(source, Path(temp) / 'project')
            rom, recovery = project.rom, project.space_recovery.duplicate_icon
            original_icon = project.resources._asset(1091, 'icon')['decoded']
            rom.write_pointer(project.resources._pointer_at(1090, 'icon'), VICTIM)
            before = rom.data
            with self.assertRaisesRegex(RomError, 'unreviewed live reference'):
                recovery.apply()
            self.assertEqual(rom.data, before)
            self.assertFalse(recovery.active)
            rom.undo()
            initial = rom.data
            recovery.apply()
            self.assertTrue(recovery.active)
            self.assertEqual(project.resources._asset(1091, 'icon')['decoded'], original_icon)
            self.assertFalse([x for x in project.validate() if x['severity'] == 'error'])
            rom.write_pointer(project.resources._pointer_at(1090, 'icon'), VICTIM - 512)
            self.assertTrue(project.space_recovery.duplicate_icon.validate())
            rom.undo()
            rom.undo()
            self.assertEqual(rom.data, initial)
            self.assertFalse(recovery.active)
            rom.redo()
            self.assertTrue(recovery.active)
            self.assertFalse([x for x in project.validate() if x['severity'] == 'error'])


if __name__ == '__main__':
    unittest.main()
