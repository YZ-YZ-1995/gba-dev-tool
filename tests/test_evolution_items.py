import struct
import unittest
from types import SimpleNamespace

from gba_tool import evolution_items as feature
from gba_tool.adapters import encode_text
from gba_tool.rom import RomImage


class EvolutionItemValidationTests(unittest.TestCase):
    def setUp(self):
        self.rom = RomImage(bytes(0x2000000))
        self.rom.add_free_range(0x1000, 0x1100, fill=0)
        for at, original, _ in feature.HOOKS:
            self.rom.authorize(at, at + len(original), 'test hook')
        self.rom.authorize(0x31E4F6, 0x31E4FC, 'test stone effect')
        self.rom.authorize(0x10000, 0x10000 + 843 * 44, 'test item table')
        self.records = {}
        for ident, name in feature.SPECIES_NAMES.items():
            self.records['species', ident] = {'name': name}
        empty = {'method': 0, 'qualifier': 0, 'parameter': 0, 'target': 0, 'auxiliary': 0}
        for ident, branches in ((1229, ((812, 1230), (814, 1231))), (1306, ((842, 1307),))):
            rows = [{'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
                    for item, target in branches]
            self.records['evolutions', ident] = {'evolutions': rows + [empty.copy() for _ in range(5 - len(rows))]}
        self.adapter = SimpleNamespace(catalogs=SimpleNamespace(_item_offset=lambda: 0x10000),
                                       get_record=lambda table, ident: self.records[table, ident])
        self.project = SimpleNamespace(rom=self.rom, adapter=self.adapter)
        with self.rom.transaction('fixture'):
            for (at, _, _), code in zip(feature.HOOKS, feature.CODE):
                dest = self.rom.allocate(len(code))
                self.rom.write(dest, code)
                self.rom.write(at, bytes.fromhex('00480047') + struct.pack('<I', 0x08000001 + dest))
            self.rom.write(feature.STONE_EFFECT, bytes.fromhex('000000008000'))
            for ident, name in feature.ITEM_NAMES.items():
                row = bytearray(44)
                row[:14] = encode_text(name, 14)
                struct.pack_into('<H', row, 14, ident)
                row[26:28] = b'\x01\x01'
                struct.pack_into('<I', row, 28, feature.STONE_CALLBACK)
                self.rom.write(0x10000 + ident * 44, row)

    def test_only_verified_items_and_complete_patch_are_accepted(self):
        self.assertEqual(feature.validate(self.project), [])
        for ident in feature.ITEM_NAMES:
            self.assertTrue(feature.is_evolution_item(self.rom, self.adapter, ident))
        self.assertFalse(feature.is_evolution_item(self.rom, self.adapter, 813))
        self.rom.write(0x10000 + 812 * 44 + 28, bytes(4))
        self.assertFalse(feature.is_evolution_item(self.rom, self.adapter, 812))
        self.assertTrue(feature.validate(self.project))

    def test_changed_evolution_or_code_is_rejected(self):
        self.records['evolutions', 1229]['evolutions'][0]['target'] = 1231
        self.assertTrue(feature.validate(self.project))
        self.records['evolutions', 1229]['evolutions'][0]['target'] = 1230
        at, end = self.rom.allocations[0]
        self.rom.write(at, b'\0')
        self.assertTrue(feature.validate(self.project))

    def test_recognized_fresh_mochi_entry_preserves_validation(self):
        from gba_tool import fresh_mochi
        self.rom.add_free_range(0x2000, 0x2100, fill=0)
        self.rom.authorize(fresh_mochi.HOOK, fresh_mochi.HOOK + len(fresh_mochi.ORIGINAL), 'fresh test')
        with self.rom.transaction('fresh entry'):
            code = fresh_mochi.program()
            at = self.rom.allocate(len(code), at=0x2000)
            self.rom.write(at, code)
            self.rom.write(fresh_mochi.HOOK, fresh_mochi.JUMP + struct.pack('<I', 0x08000001 + at))
        self.assertEqual(feature.validate(self.project), [])
        self.rom.write(at, b'\x00')
        self.assertTrue(feature.validate(self.project))

    def test_evolution_rows_without_hooks_are_rejected(self):
        self.adapter.species_count = 1320
        for at, original, _ in feature.HOOKS:
            self.rom.write(at, original)
        self.assertTrue(feature.validate(self.project))


if __name__ == '__main__':
    unittest.main()
