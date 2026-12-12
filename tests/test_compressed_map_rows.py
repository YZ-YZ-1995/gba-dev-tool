import unittest
from types import SimpleNamespace

from gba_tool.compressed_map_rows import CompressedMapRowsRecovery, authorize
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


class CompressedMapRowsTest(unittest.TestCase):
    def fixture(self):
        path = verified_rom_path()
        if path is None:
            self.skipTest('Verified source unavailable')
        rom = RomImage.from_file(path)
        resources = SimpleNamespace(rom=rom, _source_intervals=lambda: [])
        authorize(rom)
        recovery = CompressedMapRowsRecovery(rom, None, resources, lambda a, b: None)
        return rom, recovery

    def test_lossless_recovery_undo_and_corruption(self):
        rom, recovery = self.fixture()
        self.assertEqual(recovery.prepare()['bytes'], 17442)
        recovery.apply()
        self.assertTrue(recovery.active)
        self.assertEqual(recovery.validate(), [])
        self.assertEqual(sum(b - a for a, b in rom.recycled_ranges), 17442)
        self.assertFalse([x for x in rom.validate() if x['severity'] == 'error'])
        rom.undo()
        self.assertFalse(recovery.active)
        self.assertEqual(rom.data, rom.source)
        rom.redo()
        self.assertEqual(recovery.validate(), [])
        block = recovery.manifest['blocks'][0]
        rom.write(block['start'], b'!')
        self.assertTrue(recovery.validate())
        rom.undo()
        self.assertEqual(recovery.validate(), [])
        with rom.transaction('Allocate safely from the recovered near map tail'):
            at = rom.allocate(16, at=0x43d500)
            rom.write(at, b'\x55' * 16)
        self.assertEqual(recovery.validate(), [])
        self.assertFalse([x for x in rom.validate() if x['severity'] == 'error'])

    def test_new_live_alias_rejects_without_touching_maps(self):
        rom, recovery = self.fixture()
        first = recovery.manifest['blocks'][0]['start']
        rom.authorize(0x100, 0x104, 'Synthetic live alias')
        rom.write_pointer(0x100, first + 4)
        with self.assertRaisesRegex(RomError, 'unreviewed live reference'):
            recovery.apply()
        self.assertEqual(rom.read(first, 4), rom.source[first:first + 4])
        self.assertFalse(recovery.active)
        rom.undo()
        rom.write(0x100, (0x0a000000 + first + 4).to_bytes(4, 'little'))
        with self.assertRaisesRegex(RomError, 'unreviewed live reference'):
            recovery.apply()


if __name__ == '__main__':
    unittest.main()
