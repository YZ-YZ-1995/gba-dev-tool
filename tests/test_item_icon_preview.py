"""Verify browser previews resolve the active native art and palette pair."""

from pathlib import Path
from types import SimpleNamespace
import unittest

from gba_tool.adapters import UltimateEmerald55Adapter
from gba_tool.item_addition import ICON_REFERENCES, ICON_TABLE, ItemAddition
from gba_tool.item_icon import item_icon_available, preview_item_icon
from gba_tool.resources import decode_indexed_png, lz77_compress
from gba_tool.rom import RomError, RomImage


SOURCE = Path(__file__).resolve().parents[1] / "workspace" / "default" / "base.gba"


@unittest.skipUnless(SOURCE.is_file(), "Verified source ROM required")
class ItemIconPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_bytes()

    def setUp(self):
        self.rom = RomImage(self.source)
        adapter = SimpleNamespace(id=UltimateEmerald55Adapter.id, rom=self.rom)
        self.project = SimpleNamespace(rom=self.rom, adapter=adapter)

    def test_stock_icon_has_native_dimensions_and_transparency(self):
        png = preview_item_icon(self.project, 1)
        pixels, colors = decode_indexed_png(png)
        self.assertEqual((len(pixels), len(pixels[0])), (24, 24))
        self.assertEqual(len(colors), 16)
        self.assertIn(b"\0\0\0\1tRNS\0", png)
        self.assertGreater(len({pixel for row in pixels for pixel in row}), 1)
        self.assertTrue(item_icon_available(self.project, 29))
        self.assertEqual(self.rom.history, [])

    def test_empty_slots_and_invalid_streams_are_not_advertised(self):
        for identifier in (0, 72, 800, True):
            with self.subTest(identifier=identifier):
                self.assertFalse(item_icon_available(self.project, identifier))
                with self.assertRaises(RomError):
                    preview_item_icon(self.project, identifier)
        palette = self.rom.pointer(ICON_TABLE + 8 + 4)
        self.rom.authorize(palette, palette + 1, "test palette header")
        self.rom.write(palette, b"\0")
        self.assertFalse(item_icon_available(self.project, 1))
        self.rom.undo()
        art = self.rom.pointer(ICON_TABLE + 8)
        empty = lz77_compress(bytes(288))
        self.rom.authorize(art, art + len(empty), "test transparent icon")
        self.rom.write(art, empty)
        self.assertFalse(item_icon_available(self.project, 1))

    def test_expanded_icons_follow_both_live_table_references(self):
        self.rom.add_free_range(0x1F80000, 0x1FA0000)
        addition = ItemAddition(self.rom, self.project.adapter)
        addition.add_item(181, {"name": "测试", "hold_effect": 0})
        table = self.rom.pointer(ICON_REFERENCES[0])
        self.assertNotEqual(table, ICON_TABLE)
        self.assertEqual(preview_item_icon(self.project, 800), preview_item_icon(self.project, 181))
        with self.rom.transaction("test mismatched icon references"):
            self.rom.write_pointer(ICON_REFERENCES[1], ICON_TABLE)
        self.assertFalse(item_icon_available(self.project, 800))
        self.rom.undo()
        self.assertTrue(item_icon_available(self.project, 800))
