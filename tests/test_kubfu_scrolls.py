"""Validation of Kubfu scroll evolution metadata."""
import struct
import tempfile
import unittest

from gba_tool import kubfu_scrolls as scrolls
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path


@unittest.skipUnless(verified_rom_path() is not None, 'Verified source ROM required')
class UninstalledScrollValidationTests(unittest.TestCase):
    def test_base_project_and_move_addition_are_valid_but_orphan_scroll_row_is_not(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            self.assertEqual(scrolls.validate(project), [])
            self.assertFalse([row for row in project.validate() if row['severity'] == 'error'])
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY move fixture')
            project.add_move(1, {'name': '测试招式'})
            self.assertEqual(scrolls.validate(project), [])
            with project.rom.transaction('Test partially corrupted native item hook'):
                project.rom.write(scrolls.native.HOOKS[0][0], b'\0')
            self.assertTrue(scrolls.validate(project))
            project.rom.undo()
            self.assertEqual(scrolls.validate(project), [])
            with project.rom.transaction('Test orphan scroll evolution metadata'):
                at = project.adapter.species_offset('evolutions') + scrolls.SPECIES * 40 + 16
                project.rom.write(at, struct.pack('<BBHHH', 7, 0, 810, 1035, 0))
            self.assertTrue(scrolls.validate(project))


if __name__ == '__main__':
    unittest.main()
