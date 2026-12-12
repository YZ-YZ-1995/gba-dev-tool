import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.near_move_text_recovery import DONOR, START, END, MOVE_IDS


class NearMoveTextRecoveryTest(unittest.TestCase):
    def test_text_dedup_rejects_alias_and_preserves_neighbor(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('verified source unavailable')
        with TemporaryDirectory() as temporary:
            rom = RomImage.from_file(source)
            project = Project(Path(temporary), rom, source)
            recovery = project.space_recovery.near_move_text
            plan = recovery.prepare()
            self.assertEqual(plan['bytes'], 110)
            before = [project.adapter.get_record('moves', move)['description'] for move in MOVE_IDS]
            after_end = rom.read(END, 32)
            extra = project.adapter.move_offset('descriptions')
            rom.write_pointer(extra, START + 1)
            with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
                recovery.apply()
            rom.undo()
            recovery.apply()
            self.assertTrue(recovery.active)
            self.assertEqual(rom.read(END, 32), after_end)
            self.assertEqual([project.adapter.get_record('moves', move)['description'] for move in MOVE_IDS], before)
            self.assertEqual(recovery.validate(), [])
            self.assertGreaterEqual(START, 0x19551DC)
            with rom.transaction('Use near-code space'):
                self.assertEqual(rom.allocate(12, alignment=4, at=START), START)
                rom.write(START, bytes.fromhex('00bf' * 6))
            self.assertEqual(recovery.validate(), [])
            self.assertEqual(rom.read(END, 32), after_end)
            rom.undo()
            rom.undo()
            self.assertFalse(recovery.active)
            self.assertEqual(rom.read(START, END - START), rom.source[START:END])
            self.assertEqual(rom.read(DONOR, 22), rom.source[DONOR:START])
            rom.redo()
            self.assertEqual(recovery.validate(), [])


if __name__ == '__main__':
    unittest.main()
