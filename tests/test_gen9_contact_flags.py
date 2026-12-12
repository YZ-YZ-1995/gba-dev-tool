import unittest
from types import SimpleNamespace

from gba_tool import gen9_contact_flags as flags
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


@unittest.skipUnless(verified_rom_path(), 'Verified source ROM required')
class ContactFlagTests(unittest.TestCase):
    def setUp(self):
        self.rom = RomImage.from_file(verified_rom_path())
        self.stats = 0x1000000
        self.rom.authorize(self.stats, self.stats + 1007 * 12, 'test move table')
        names = {}
        with self.rom.transaction('Prepare original contact flags'):
            for ident, name, raw in flags.ROWS:
                self.rom.write(self.stats + ident * 12, bytes.fromhex(raw))
                names[ident] = name
        manager = SimpleNamespace(active=True, layout={'count': 1007}, offset=lambda _: self.stats)
        adapter = SimpleNamespace(get_record=lambda table, ident: {'name': names[ident]})
        self.project = SimpleNamespace(rom=self.rom, move_addition=manager, adapter=adapter)

    def test_changes_only_the_selected_contact_bits(self):
        before = self.rom.data
        result = flags.install(self.project)
        self.assertEqual(result, [row[0] for row in flags.ROWS])
        changed = {self.stats + ident * 12 + 8 for ident in result}
        self.assertEqual({at for at, (a, b) in enumerate(zip(before, self.rom.data)) if a != b}, changed)
        for at in changed:
            self.assertEqual((before[at], self.rom.data[at]), (0x33, 0x32))
        self.assertTrue(self.rom.undo())
        self.assertEqual(self.rom.data, before)

    def test_rejects_a_changed_row_before_any_writes(self):
        at = self.stats + flags.ROWS[2][0] * 12
        with self.rom.transaction('modify fixture'):
            self.rom.write(at + 1, b'\x01')
        before = self.rom.data
        with self.assertRaises(RomError):
            flags.install(self.project)
        self.assertEqual(self.rom.data, before)


if __name__ == '__main__':
    unittest.main()
