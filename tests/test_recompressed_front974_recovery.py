import unittest
from pathlib import Path
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.recompressed_front974_recovery import RecompressedFront974Recovery, START, TAIL, END


class RecompressedFront974Test(unittest.TestCase):
    def test_rejects_alias_and_preserves_pixels_on_recovery(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(source)
        project = Project(Path('artifacts/unused_front974_test'), rom, source)
        recovery = RecompressedFront974Recovery(rom, project.adapter, project.resources,
                                               project.space_recovery._authorize)
        original = project.resources._asset(974, 'front_sprite')['decoded']
        self.assertEqual(recovery.prepare()['bytes'], 106)
        other = project.resources._pointer_at(1079, 'front_sprite')
        rom.write_pointer(other, START + 4)
        with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
            recovery.apply()
        rom.undo()
        recovery.apply()
        self.assertTrue(recovery.active)
        self.assertEqual(project.resources._asset(974, 'front_sprite')['decoded'], original)
        self.assertEqual(rom.read(TAIL, END - TAIL), b'\xff' * (END - TAIL))
        self.assertEqual(recovery.validate(), [])
        project.space_recovery._authorize(0xD15521, 0xD15522)
        rom.write(0xD15521, bytes([rom.read(0xD15521, 1)[0] ^ 1]))
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.write_pointer(other, TAIL)
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.undo()
        self.assertFalse(recovery.active)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
