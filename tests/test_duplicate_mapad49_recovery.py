import unittest
from pathlib import Path
from gba_tool.duplicate_mapad49_recovery import DuplicateMapad49Recovery, END, ORIGINAL, POINTER, START
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path

class DuplicateMapad49Test(unittest.TestCase):
    def test_recovery_alias_and_undo_redo(self):
        source = verified_rom_path()
        if source is None: self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(source)
        project = Project(Path('artifacts/unused_mapad49_test'), rom, source)
        recovery = DuplicateMapad49Recovery(rom, project.adapter, project.resources, project.space_recovery._authorize)
        self.assertEqual(recovery.prepare()['bytes'], 308)
        original = rom.read(START, END - START)
        self.assertEqual(original, rom.read(ORIGINAL, END - START))
        alias = project.resources._pointer_at(1079, 'front_sprite')
        rom.write_pointer(alias, START + 4)
        with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
            recovery.apply()
        rom.undo()
        recovery.apply()
        self.assertTrue(recovery.active)
        self.assertEqual(rom.pointer(POINTER), ORIGINAL)
        self.assertEqual(recovery.validate(), [])
        rom.undo()
        self.assertFalse(recovery.active)
        self.assertEqual(rom.pointer(POINTER), START)
        self.assertEqual(rom.read(START, END - START), original)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
        project.space_recovery._authorize(ORIGINAL, ORIGINAL + 1)
        rom.write(ORIGINAL, bytes([rom.read(ORIGINAL, 1)[0] ^ 1]))
        self.assertTrue(recovery.validate())
        rom.undo()
        self.assertEqual(recovery.validate(), [])

if __name__ == '__main__': unittest.main()
