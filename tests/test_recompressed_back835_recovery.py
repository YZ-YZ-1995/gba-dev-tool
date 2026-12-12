import unittest
from pathlib import Path
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.recompressed_back835_recovery import RecompressedBack835Recovery, START, TAIL, END


class RecompressedBack835Test(unittest.TestCase):
    def test_rejects_alias_and_preserves_pixels_on_recovery(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(source)
        project = Project(Path('artifacts/unused_back835_test'), rom, source)
        recovery = RecompressedBack835Recovery(rom, project.adapter, project.resources,
                                               project.space_recovery._authorize)
        original = project.resources._asset(835, 'back_sprite')['decoded']
        self.assertEqual(recovery.prepare()['bytes'], 73)
        other = project.resources._pointer_at(1079, 'back_sprite')
        rom.write_pointer(other, START + 4)
        with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
            recovery.apply()
        rom.undo()
        recovery.apply()
        self.assertTrue(recovery.active)
        self.assertEqual(project.resources._asset(835, 'back_sprite')['decoded'], original)
        self.assertEqual(rom.read(TAIL, END - TAIL), b'\xff' * (END - TAIL))
        self.assertEqual(recovery.validate(), [])
        project.space_recovery._authorize(0x11DF573, 0x11DF574)
        rom.write(0x11DF573, bytes([rom.read(0x11DF573, 1)[0] ^ 1]))
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.write_pointer(other, TAIL)
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.undo()
        self.assertFalse(recovery.active)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
