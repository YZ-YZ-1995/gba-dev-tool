import unittest
import struct
from pathlib import Path
from gba_tool.duplicate_maps252_recovery import DuplicateMapa545Recovery, DuplicateMapa61fRecovery, DuplicateMapa7e7Recovery
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path

class DuplicateMaps252Test(unittest.TestCase):
    def test_recovery_alias_and_undo_redo(self):
        source = verified_rom_path()
        if source is None: self.skipTest('Verified source unavailable')
        for cls in (DuplicateMapa545Recovery, DuplicateMapa61fRecovery, DuplicateMapa7e7Recovery):
            with self.subTest(cls=cls.__name__):
                rom = RomImage.from_file(source)
                project = Project(Path('artifacts/unused_maps252_test'), rom, source)
                rec = cls(rom, project.adapter, project.resources, project.space_recovery._authorize)
                self.assertEqual(rec.prepare()['bytes'], 252)
                original = rom.read(rec.start, rec.end - rec.start)
                self.assertEqual(original, rom.read(rec.original, rec.end - rec.start))
                alias = project.resources._pointer_at(1079, 'front_sprite')
                for bank in ((8, 10, 12) if cls is DuplicateMapa7e7Recovery else (8,)):
                    rom.write(alias, struct.pack('<I', (bank << 24) + rec.start + 4))
                    with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
                        rec.apply()
                    rom.undo()
                rec.apply()
                self.assertTrue(rec.active)
                self.assertEqual(rom.pointer(rec.pointer), rec.original)
                self.assertEqual(rec.validate(), [])
                rom.undo()
                self.assertFalse(rec.active)
                self.assertEqual(rom.pointer(rec.pointer), rec.start)
                self.assertEqual(rom.read(rec.start, rec.end - rec.start), original)
                rom.redo()
                self.assertEqual(rec.validate(), [])
                project.space_recovery._authorize(rec.original, rec.original + 1)
                rom.write(rec.original, bytes([rom.read(rec.original, 1)[0] ^ 1]))
                self.assertTrue(rec.validate())
                rom.undo()
                self.assertEqual(rec.validate(), [])

if __name__ == '__main__': unittest.main()
