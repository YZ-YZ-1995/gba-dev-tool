import unittest
from pathlib import Path

from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.recompressed_front536_recovery import RecompressedFront536Recovery, START, TAIL, END


class RecompressedFront536Test(unittest.TestCase):
    def test_rejects_new_alias_and_preserves_pixels_on_recovery(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(source)
        project = Project(Path('artifacts/unused_front536_test'), rom, source)
        recovery = RecompressedFront536Recovery(rom, project.adapter, project.resources,
                                                 project.space_recovery._authorize)
        original = project.resources._asset(536, 'front_sprite')['decoded']
        plan = recovery.prepare()
        self.assertEqual(plan['bytes'], 228)
        other = project.resources._pointer_at(535, 'front_sprite')
        rom.write_pointer(other, START + 4)
        with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
            recovery.apply()
        rom.undo()
        recovery.apply()
        self.assertTrue(recovery.active)
        self.assertEqual(project.resources._asset(536, 'front_sprite')['decoded'], original)
        self.assertEqual(rom.read(TAIL, END - TAIL), b'\xff' * (END - TAIL))
        self.assertEqual(recovery.validate(), [])
        rom.write_pointer(other, TAIL)
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.undo()
        self.assertFalse(recovery.active)
        self.assertEqual(project.resources._asset(536, 'front_sprite')['decoded'], original)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
