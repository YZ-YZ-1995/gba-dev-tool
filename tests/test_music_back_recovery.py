import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.music_back_recovery import MusicBackRecovery, TRACKS, VICTIMS, DONOR, SIZE
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'workspace/default/base.gba'


def track_event(data, start, target):
    pc, stack, running = start, [], None
    for _ in range(10000):
        at, command = pc, data[pc]
        if command < 0x80:
            if running is None:
                raise AssertionError(f'No running command at {pc:X}')
            command = running
        else:
            pc += 1
        if command >= 0xCF:
            running = command
            for _ in range(2 if command == 0xCF else 3):
                if data[pc] >= 0x80:
                    break
                pc += 1
        elif 0xBA <= command <= 0xC5:
            if command in (0xBD, 0xBE, 0xBF, 0xC0, 0xC1, 0xC4):
                running = command
            pc += 1
        elif command <= 0xB0:
            pass
        elif command == 0xB1:
            break
        elif command in (0xB2, 0xB3):
            destination = struct.unpack_from('<I', data, pc)[0] - 0x08000000
            pc += 4
            if command == 0xB3:
                stack.append(pc)
            pc = destination
        elif command == 0xB4:
            if stack:
                pc = stack.pop()
        else:
            raise AssertionError(f'Unexpected music command {command:X} at {at:X}')
        if at <= target < pc:
            return at, pc, command
    raise AssertionError('Track target was not reached')


@unittest.skipUnless(SOURCE.exists(), 'verified source ROM not available')
class MusicBackRecoveryTests(unittest.TestCase):
    def test_source_music_matches_cross_command_boundaries(self):
        data = SOURCE.read_bytes()
        self.assertEqual(track_event(data, TRACKS[0][0], TRACKS[0][3]), (0x968EA0, 0x968EA3, 0xCF))
        self.assertEqual(track_event(data, TRACKS[1][0], TRACKS[1][3]), (0x93879F, 0x9387A1, 0xC2))
        self.assertEqual(data[0x968EA0:0x968EA6], bytes.fromhex('cf 54 78 98 be 08'))
        self.assertEqual(data[0x93879F:0x9387A3], bytes.fromhex('c2 2c be 08'))

    def test_recovery_preserves_track_and_duplicate_images(self):
        with TemporaryDirectory() as temporary:
            project = Project(temporary, RomImage.from_file(SOURCE), SOURCE)
            manager = MusicBackRecovery(project.rom, project.adapter, project.resources, project.space_recovery._authorize)
            before = [project.rom.read(start, end - start) for start, end, *_ in TRACKS]
            self.assertEqual(manager.prepare()['bytes'], 2 * SIZE)
            manager.apply()
            self.assertTrue(manager.active)
            self.assertEqual(manager.validate(), [])
            for species, _ in VICTIMS:
                self.assertEqual(project.rom.pointer(project.resources._pointer_at(species, 'back_sprite')), DONOR)
            self.assertEqual(before, [project.rom.read(start, end - start) for start, end, *_ in TRACKS])
            project.rom.undo()
            self.assertFalse(manager.active)
            for species, start in VICTIMS:
                self.assertEqual(project.rom.pointer(project.resources._pointer_at(species, 'back_sprite')), start)


if __name__ == '__main__':
    unittest.main()
