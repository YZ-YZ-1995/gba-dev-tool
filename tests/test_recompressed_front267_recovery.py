import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.project import Project
from gba_tool.recompressed_front267_recovery import END, START, TAIL, RecompressedFront267Recovery, _full
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


class RecompressedFront267Test(unittest.TestCase):
    def test_full_output_and_new_alias(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        with TemporaryDirectory() as temporary:
            rom = RomImage.from_file(source)
            project = Project(Path(temporary), rom, source)
            recovery = RecompressedFront267Recovery(rom, project.adapter, project.resources,
                                                     project.space_recovery._authorize)
            original = _full(rom.source[START:END])[1]
            self.assertEqual(len(original), 4098)
            self.assertEqual(recovery.prepare()['bytes'], 448)
            other = project.resources._pointer_at(266, 'front_sprite')
            rom.write_pointer(other, START + 4)
            with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
                recovery.apply()
            rom.undo()
            recovery.apply()
            self.assertTrue(recovery.active)
            self.assertEqual(_full(rom.read(START, TAIL - START))[1], original)
            self.assertEqual(recovery.validate(), [])
            with rom.transaction('Check usable contiguous space'):
                self.assertEqual(rom.allocate(448, alignment=4, at=TAIL), TAIL)
            rom.undo()
            rom.undo()
            self.assertFalse(recovery.active)
            self.assertEqual(rom.read(START, END - START), rom.source[START:END])
            rom.redo()
            self.assertEqual(recovery.validate(), [])


if __name__ == '__main__':
    unittest.main()
