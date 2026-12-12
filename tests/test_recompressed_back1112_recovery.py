import unittest
from pathlib import Path
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.recompressed_back1112_recovery import RecompressedBack1112Recovery, START, TAIL, END


class RecompressedBack1112Test(unittest.TestCase):
    def test_rejects_alias_and_preserves_pixels_on_recovery(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(source)
        project = Project(Path('artifacts/unused_back1112_test'), rom, source)
        recovery = RecompressedBack1112Recovery(rom, project.adapter, project.resources,
                                               project.space_recovery._authorize)
        original = project.resources._asset(1112, 'back_sprite')['decoded']
        self.assertEqual(recovery.prepare()['bytes'], 94)
        other = project.resources._pointer_at(1079, 'back_sprite')
        rom.write_pointer(other, START + 4)
        with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
            recovery.apply()
        rom.undo()
        recovery.apply()
        self.assertTrue(recovery.active)
        self.assertEqual(project.resources._asset(1112, 'back_sprite')['decoded'], original)
        self.assertEqual(rom.read(TAIL, END - TAIL), b'\xff' * (END - TAIL))
        self.assertEqual(recovery.validate(), [])
        project.space_recovery._authorize(0x11E8F0D, 0x11E8F0E)
        rom.write(0x11E8F0D, bytes([rom.read(0x11E8F0D, 1)[0] ^ 1]))
        self.assertTrue(recovery.validate())
        rom.undo()
        stat_site = project.adapter.species_offset('species') + 695 * 28 + 3
        rom.write(stat_site, bytes([rom.read(stat_site, 1)[0] ^ 1]))
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.write_pointer(other, TAIL)
        self.assertTrue(recovery.validate())
        rom.undo()
        rom.undo()
        self.assertFalse(recovery.active)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
