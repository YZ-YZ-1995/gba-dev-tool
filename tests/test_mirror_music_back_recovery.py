import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from gba_tool.mirror_music_back_recovery import DONOR, SIZE, SPECIES, TRACKS, VICTIM
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path


class MirrorMusicBackRecoveryTests(unittest.TestCase):
    def test_music_matches_cross_non_pointer_events(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        data = source.read_bytes()
        for start, end, _, sites in TRACKS:
            pos, running, events = start, None, []
            while pos < end:
                at, command = pos, data[pos]
                pos += 1
                if command < 0x80:
                    self.assertIsNotNone(running)
                    command, pos = running, pos - 1
                if command <= 0xB0 or command in (0xB1, 0xB4):
                    pass
                elif command in (0xB2, 0xB3):
                    pos += 4
                elif command == 0xB5:
                    pos += 5
                elif command == 0xB9:
                    pos += 3
                elif 0xBA <= command <= 0xC8:
                    running, pos = command, pos + 1
                elif command == 0xCD:
                    pos += 2
                elif command == 0xCE:
                    pos += data[pos] < 0x80
                elif command >= 0xCF:
                    running = command
                    for _ in range(3):
                        if data[pos] >= 0x80:
                            break
                        pos += 1
                else:
                    self.fail(f'Unexpected M4A command {command:X} at {at:X}')
                events.append((at, pos, command))
            for site in sites:
                overlapping = [cmd for a, b, cmd in events if a < site + 4 and site < b]
                self.assertGreaterEqual(len(overlapping), 2)
                self.assertEqual(overlapping[-1], 0xBE)
                self.assertFalse(set(overlapping) & {0xB2, 0xB3, 0xB5})

    def test_mirror_alias_rejected_and_recovery_replays(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        with tempfile.TemporaryDirectory() as temp:
            project = Project.create(source, Path(temp) / 'project')
            rom, recovery = project.rom, project.space_recovery.mirror_music_back
            original = project.resources._asset(SPECIES, 'back_sprite')['decoded']
            tracks = [(start, rom.read(start, end-start)) for start, end, *_ in TRACKS]
            alias = project.resources._pointer_at(1, 'back_sprite')
            rom.write(alias, struct.pack('<I', 0x0A000000 + VICTIM + 4))
            with self.assertRaisesRegex(RomError, 'unreviewed live reference'):
                recovery.apply()
            rom.undo()
            recovery.apply()
            self.assertTrue(recovery.active)
            self.assertEqual(rom.pointer(project.resources._pointer_at(SPECIES, 'back_sprite')), DONOR)
            self.assertEqual(project.resources._asset(SPECIES, 'back_sprite')['decoded'], original)
            self.assertEqual([(start, rom.read(start, len(data))) for start, data in tracks], tracks)
            self.assertFalse([x for x in project.validate() if x['severity'] == 'error'])
            expected = hashlib.sha256(rom.data).digest()
            project.save()
            reopened = Project.open(Path(temp) / 'project')
            self.assertEqual(hashlib.sha256(reopened.rom.data).digest(), expected)
            self.assertTrue(reopened.space_recovery.mirror_music_back.active)
            self.assertEqual(reopened.resources._asset(SPECIES, 'back_sprite')['decoded'], original)
            self.assertEqual(reopened.space_recovery.mirror_music_back.validate(), [])
            self.assertEqual(reopened.rom.read(DONOR, SIZE), project.rom.source[DONOR:DONOR+SIZE])


if __name__ == '__main__':
    unittest.main()
