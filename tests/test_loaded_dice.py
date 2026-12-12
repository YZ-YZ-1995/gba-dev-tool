"""Isolated Loaded Dice installation and reference validation."""
import struct
import unittest
from types import SimpleNamespace

from gba_tool import loaded_dice as item
from gba_tool import duplicate_mapaeec_recovery as recovery
from gba_tool.adapters import encode_text
from gba_tool.catalogs import CatalogManager
from gba_tool.rom import GBA_BASE, RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.static_icons import SOURCE_COUNT


@unittest.skipUnless(verified_rom_path(), 'Verified ROM required')
class LoadedDiceTests(unittest.TestCase):
    def test_map_recovery_rejects_unreviewed_mirrored_or_interior_references(self):
        rom = RomImage(verified_rom_path().read_bytes())
        near = 0x1f00700
        rom._data[recovery.POINTER:recovery.POINTER+4] = struct.pack('<I', GBA_BASE+recovery.ORIGINAL)
        rom._data[item.HOOK:item.HOOK+4] = item._bl(GBA_BASE+item.HOOK, GBA_BASE+near)
        rom._data[item.TARGET:item.TARGET+len(item.entry())] = item.entry()
        rom._data[near:near+12] = item.veneer(GBA_BASE+item.TARGET)
        rom._snapshot = None
        rom.allocations = [(item.TARGET, item.TARGET+len(item.entry())), (near, near+12)]
        rom.recycled_ranges = [(recovery.START, recovery.END)]
        manager = recovery.DuplicateMapaeecRecovery(
            rom, SimpleNamespace(species_count=SOURCE_COUNT), SimpleNamespace(rom=rom), lambda *args: None)
        manager._reference_check(True)
        for address in (GBA_BASE+item.TARGET+2, 0x0A000000+item.TARGET+1,
                        0x0C000000+item.TARGET+1):
            rom._data[0x1f00800:0x1f00804] = struct.pack('<I', address)
            rom._snapshot = None
            with self.assertRaisesRegex(RomError, 'unreviewed live mirror reference'):
                manager._reference_check(True)

    def test_install_registers_separate_text_and_strict_map_reference(self):
        rom = RomImage(verified_rom_path().read_bytes())
        table, near = 0x1000000, 0x1f00700
        rom._data[table:table+840*44] = b'\0'*(840*44)
        rom._data[table+item.ITEM*44:table+item.ITEM*44+14] = encode_text('机变骰子', 14)
        struct.pack_into('<I', rom._data, 0xd7490, GBA_BASE+table)
        for a, b in ((item.TARGET, item.TARGET+64), (item.TEXT, item.TEXT+32), (near, near+128)):
            rom._data[a:b] = b'\xff'*(b-a)
        rom._snapshot = None
        rom.recycled_ranges = [(item.TARGET, item.TARGET+64), (item.TEXT, item.TEXT+32), (near, near+128)]
        row = table+item.ITEM*44
        rom.authorize(row, row+44, 'test item row')
        project = SimpleNamespace(rom=rom, item_addition=SimpleNamespace(offset=table, new_id_count=40))
        before = rom.data
        near, target, text = item.install(project)
        self.assertEqual(item.code_reference(rom), near+8)
        self.assertEqual(item.validate(project), [])
        catalog = SimpleNamespace(rom=rom, _source_text={('items', item.ITEM): None},
                                  _description_at=lambda table, index, source=False: row+20)
        catalog._text = lambda start: CatalogManager._text(catalog, start)
        self.assertEqual(CatalogManager._description(catalog, 'items', item.ITEM)[0], item.DESCRIPTION)
        rom._data[target] ^= 1
        self.assertIsNone(item.code_reference(rom))
        rom._data[target] ^= 1
        rom._data[near+8] ^= 1
        self.assertIsNone(item.code_reference(rom))
        rom._data[near+8] ^= 1
        rom.allocations.remove((target, target+len(item.entry())))
        self.assertIsNone(item.code_reference(rom))
        rom.allocations.append((target, target+len(item.entry())))
        rom.undo()
        self.assertEqual(rom.data, before)


if __name__ == '__main__': unittest.main()
