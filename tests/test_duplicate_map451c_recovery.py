import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from gba_tool.duplicate_map451c_recovery import DuplicateMap451cRecovery, END, ORIGINAL, POINTER, START
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


class DuplicateMap451cTest(unittest.TestCase):
    def test_recovery_alias_and_undo_redo(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(source)
        project = Project(Path('artifacts/unused_map451c_test'), rom, source)
        recovery = next(x for x in project.space_recovery.extra_recompressed_sprites
                        if isinstance(x, DuplicateMap451cRecovery))
        self.assertEqual(recovery.prepare()['bytes'], 1122)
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
        self.assertEqual(rom.read(ORIGINAL, END - START), original)
        self.assertEqual(recovery.validate(), [])
        rom.undo()
        self.assertFalse(recovery.active)
        self.assertEqual(rom.pointer(POINTER), START)
        self.assertEqual(rom.read(START, END - START), original)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
        icon_cell = project.resources._pointer_at(1079, 'icon')
        rom.write(icon_cell, (0x0A000000 + START).to_bytes(4, 'little'))
        recovery.adapter = SimpleNamespace(species_count=1201)
        old_resources = recovery.resources
        recovery.resources = SimpleNamespace(_pointer_at=lambda species, kind: icon_cell)
        with patch('gba_tool.static_icons.icon_offset', return_value=START):
            self.assertEqual(recovery.validate(), [])
        recovery.resources = old_resources
        recovery.adapter = project.adapter
        rom.undo()
        project.space_recovery._authorize(ORIGINAL, ORIGINAL + 1)
        rom.write(ORIGINAL, bytes([rom.read(ORIGINAL, 1)[0] ^ 1]))
        self.assertTrue(recovery.validate())
        rom.undo()
        self.assertEqual(recovery.validate(), [])


if __name__ == '__main__':
    unittest.main()
