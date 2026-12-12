import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.adapters import encode_text
import gba_tool.item_addition as module
from gba_tool.item_addition import ItemAddition
from gba_tool.rom import GBA_BASE, RomError, RomImage


class ItemAdditionTests(unittest.TestCase):
    def manager(self):
        data = bytearray(b"\xff" * 0x2000000)
        for at, expected in module.EVIDENCE:
            data[at:at + len(bytes.fromhex(expected))] = bytes.fromhex(expected)
        for at in module.ICON_REFERENCES:
            struct.pack_into("<I", data, at, GBA_BASE + module.ICON_TABLE)
        row = bytearray(44)
        row[:14] = encode_text("New Item", 14)
        data[module.NEW_ITEM_OFFSET:module.NEW_ITEM_OFFSET + 44] = row
        row[:14] = encode_text("强制锻炼器", 14)
        struct.pack_into("<H", row, 14, 181)
        row[18], row[26], row[27] = 24, 1, 4
        struct.pack_into("<I", row, 20, GBA_BASE + 0x500)
        data[0x500:0x502] = b"\x00\xff"
        at = module.ITEM_TABLE + 181 * 44
        data[at:at + 44] = row
        rom = RomImage(bytes(data))
        with patch.object(module, "VERIFIED_SHA256", hashlib.sha256(data).hexdigest()):
            manager = ItemAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        return rom, manager

    def test_real_addition_relocates_icons_both_callers_and_undo_redo(self):
        rom, manager = self.manager()
        self.assertTrue(manager.can_add)
        rom.add_free_range(0x1F80000, 0x1F84000)
        self.assertEqual(manager.add_item(181, {"name": "训练装置", "price": 300, "description": "努力值翻倍。"}), 800)
        self.assertTrue(manager.active)
        self.assertFalse(manager.can_add)
        self.assertEqual(manager.validate(), [])
        self.assertEqual([rom.pointer(at) for at in module.ICON_REFERENCES], [0x1F80000] * 2)
        self.assertEqual(rom.read(module.NEW_ITEM_OFFSET + 14, 2), struct.pack("<H", 800))
        self.assertEqual(rom.read(module.NEW_ITEM_OFFSET + 18, 1), b"\x18")
        self.assertEqual(len(rom.history), 1)
        rom.undo()
        self.assertEqual(rom.data, rom.source)
        self.assertTrue(manager.can_add)
        rom.redo()
        self.assertEqual(manager.validate(), [])
        with self.assertRaises(RomError):
            manager.add_item(181, {"name": "第二道具"})

    def test_no_free_space_and_invalid_input_leave_source_untouched(self):
        rom, manager = self.manager()
        for template, fields in [(13, {"name": "伤药二"}), (181, {}), (181, {"name": "测试", "price": -1}), (181, {"name": "测试", "pocket": 5})]:
            with self.subTest(template=template, fields=fields), self.assertRaises(RomError):
                manager.add_item(template, fields)
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.add_item(181, {"name": "测试"})
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.history, [])

    def test_explicit_placeholder_has_no_template_hold_effect(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F84000)
        manager.add_item(181, {"name": "待实现", "hold_effect": 0})
        self.assertEqual(rom.read(module.NEW_ITEM_OFFSET + 18, 1), b"\x00")
        self.assertEqual(manager.validate(), [])

    def test_validation_rejects_half_activation_tampered_icons_and_callbacks(self):
        rom, manager = self.manager()
        rom.write(module.NEW_ITEM_OFFSET + 14, struct.pack("<H", 800))
        self.assertTrue(manager.validate())
        rom.undo()
        rom.add_free_range(0x1F80000, 0x1F84000)
        manager.add_item(181, {"name": "测试"})
        icons = rom.pointer(module.ICON_REFERENCES[0])
        rom.write(icons, b"\x00")
        self.assertTrue(manager.validate())
        rom.undo()
        rom.write(module.NEW_ITEM_OFFSET + 18, b"\x16")
        self.assertTrue(manager.validate())
        rom.undo()
        self.assertEqual(manager.validate(), [])

    def test_unverified_source_does_not_authorize_writes(self):
        rom = RomImage(bytes(192))
        with self.assertRaises(RomError):
            ItemAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        self.assertEqual(rom.regions, [])


if __name__ == "__main__":
    unittest.main()
