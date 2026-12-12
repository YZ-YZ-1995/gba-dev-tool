import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.project import Project
from gba_tool.recompressed_front453_recovery import RecompressedFront453Recovery, START, TAIL, END, SPECIES, _full_decode
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


class RecompressedFront453Test(unittest.TestCase):
    def test_recovery_preserves_final_token_and_refuses_new_alias(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        with TemporaryDirectory() as temporary:
            rom = RomImage.from_file(source)
            project = Project(Path(temporary), rom, source)
            recovery = RecompressedFront453Recovery(rom, project.adapter, project.resources,
                                                     project.space_recovery._authorize)
            original = _full_decode(rom.source[START:END])[0]
            self.assertEqual(len(original), 4104)
            self.assertEqual(recovery.prepare()['bytes'], 215)
            other = project.resources._pointer_at(452, 'front_sprite')
            rom.write_pointer(other, START + 4)
            with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
                recovery.apply()
            rom.undo()
            recovery.apply()
            self.assertTrue(recovery.active)
            self.assertEqual(_full_decode(rom.read(START, TAIL - START))[0], original)
            self.assertEqual(recovery.validate(), [])
            with rom.transaction('Check usable contiguous space'):
                self.assertEqual(rom.allocate(200, alignment=4, at=TAIL), TAIL)
            rom.undo()
            rom.undo()
            self.assertFalse(recovery.active)
            self.assertEqual(rom.read(START, END - START), rom.source[START:END])
            rom.redo()
            self.assertEqual(recovery.validate(), [])

    def test_complete_final_token_is_required(self):
        with self.assertRaises(RomError):
            _full_decode(bytes.fromhex('1000100000'))


if __name__ == '__main__':
    unittest.main()
