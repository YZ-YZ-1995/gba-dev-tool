import hashlib
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import (ADAPTERS, EGG_OFFSET, MOVE_DESCRIPTION_OFFSET, ULTIMATE_SHA256,
                               UltimateEmerald55Adapter, detect_adapter, encode_text)
from gba_tool.catalogs import (ABILITY_COUNT, ABILITY_DESCRIPTIONS_OFFSET, ABILITY_NAMES_OFFSET,
                               ITEM_COUNT, ITEM_OFFSET, ITEM_STRIDE, CatalogManager)
from gba_tool.rom import GBA_BASE, RomError, RomImage


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = bytearray(0x2000000)
        data[0x1000:0x1004] = encode_text("ABC")
        data[0x2000:0x2004] = encode_text("DEF")
        for i in range(ABILITY_COUNT):
            data[ABILITY_NAMES_OFFSET + i * 13:ABILITY_NAMES_OFFSET + (i + 1) * 13] = encode_text("", 13)
            struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + i * 4, GBA_BASE + 0x2000)
        data[ABILITY_NAMES_OFFSET + 9 * 13:ABILITY_NAMES_OFFSET + 10 * 13] = encode_text("静电", 13)
        for i in range(ITEM_COUNT):
            at = ITEM_OFFSET + i * ITEM_STRIDE
            data[at:at + 14] = encode_text("大师球" if i == 1 else "", 14)
            struct.pack_into("<HHBBI", data, at + 14, i, 1200, 9, 10, GBA_BASE + 0x2000)
            data[at + 26:at + 28] = bytes([1, 4])
            data[at + 28:at + 44] = b"\xa7" * 16
        for i in range(906):
            struct.pack_into("<I", data, 0x1250000 + i * 32 + 16, GBA_BASE + 0x1000)
        for i in range(937):
            struct.pack_into("<I", data, MOVE_DESCRIPTION_OFFSET + i * 4, GBA_BASE + 0x1000)
        cls.fixture = bytes(data)

    def load(self, data=None):
        self.rom = RomImage(self.fixture if data is None else data)
        self.adapter = SimpleNamespace(rom=self.rom, id="ultimate-emerald-55")
        self.catalog = CatalogManager(self.rom, self.adapter)

    def setUp(self):
        self.load()

    def test_names_and_all_record_noop_roundtrip(self):
        self.assertEqual(self.catalog.get_record("abilities", 9)["name"], "静电")
        self.assertEqual(self.catalog.get_record("items", 1)["name"], "大师球")
        for table in self.catalog.tables:
            for record in self.catalog.records(table):
                self.catalog.update_record(table, record["id"], record)
        self.assertEqual(self.rom.data, self.rom.source)
        self.assertEqual(self.rom.history, [])
        self.assertEqual(self.catalog.validate(), [])

    def test_atomic_fields_undo_redo_preserve_identity_and_callbacks(self):
        at = ITEM_OFFSET + ITEM_STRIDE
        before = self.catalog.get_record("items", 1)
        self.catalog.update_record("items", 1, {"name": "测试球", "price": 3000, "hold_effect": 10,
                                                "hold_param": 40, "pocket": 2, "item_type": 5})
        after = self.catalog.get_record("items", 1)
        self.assertEqual(after["price"], 3000)
        self.assertEqual(after["name"], "测试球")
        for pos, size in [(14, 2), (24, 2), (28, 16)]:
            self.assertEqual(self.rom.read(at + pos, size), self.rom.source[at + pos:at + pos + size])
        self.assertEqual(len(self.rom.history), 1)
        self.assertEqual(self.catalog.validate(), [])
        self.rom.undo()
        self.assertEqual(self.catalog.get_record("items", 1), before)
        self.rom.redo()
        self.assertEqual(self.catalog.get_record("items", 1), after)
        for fields in [{"price": -1}, {"price": True}, {"name": "测试", "pocket": 6},
                       {"field_use_function": 0x08012345}, {"id": 2}, {"name": "这名字实在太长了"}]:
            with self.subTest(fields=fields), self.assertRaises(RomError):
                self.catalog.update_record("items", 1, fields)
            self.assertEqual(self.catalog.get_record("items", 1), after)

    def test_shared_catalog_description_requires_approved_copy(self):
        with self.assertRaisesRegex(RomError, "approved free"):
            self.catalog.update_record("abilities", 9, {"name": "测试", "description": "X"})
        self.assertEqual(self.rom.data, self.rom.source)
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        self.catalog.update_record("abilities", 9, {"description": "新说明"})
        self.assertEqual(self.catalog.get_record("abilities", 9)["description"], "新说明")
        self.assertEqual(self.catalog.get_record("abilities", 10)["description"], "DEF")
        self.assertEqual(self.catalog.get_record("items", 1)["description"], "DEF")
        self.assertEqual(self.catalog.validate(), [])
        self.rom.undo()
        self.assertEqual(self.rom.data, self.rom.source)
        self.assertEqual(self.rom.allocations, [])

    def test_exact_allocated_descriptions_share_across_catalogs_and_later_edits_detach(self):
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        with self.rom.transaction("Batch with one exact description payload"):
            for table, index in (("abilities", 9), ("items", 1), ("abilities", 10)):
                self.catalog.update_record(table, index, {"description": "共同文本"})
        pointers = [self.catalog._description_at(table, index)
                    for table, index in (("abilities", 9), ("items", 1), ("abilities", 10))]
        shared = self.rom.pointer(pointers[0])
        self.assertEqual([self.rom.pointer(at) for at in pointers], [shared] * 3)
        self.assertEqual(self.rom.allocations, [(shared, shared + len(encode_text("共同文本")))])
        installed = self.rom.data
        self.catalog.update_record("items", 1, {"description": "短"})
        self.assertNotEqual(self.rom.pointer(pointers[1]), shared)
        self.assertEqual(self.catalog.get_record("abilities", 9)["description"], "共同文本")
        self.assertEqual(self.catalog.get_record("abilities", 10)["description"], "共同文本")
        self.assertEqual(self.rom.read(shared, len(encode_text("共同文本"))), encode_text("共同文本"))
        self.assertEqual(self.catalog.validate(), [])
        self.rom.undo()
        self.assertEqual(self.rom.data, installed)
        self.rom.undo()
        self.assertEqual(self.rom.data, self.rom.source)
        self.assertEqual(self.rom.allocations, [])
        self.rom.redo()
        self.assertEqual(self.rom.data, installed)

    def test_reuse_uses_complete_encoded_bytes_and_excludes_suffix_and_native_source(self):
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        self.catalog.update_record("abilities", 9, {"description": "ABC"})
        first = self.rom.pointer(self.catalog._description_at("abilities", 9))
        # Native Dex text contains the same bytes, but new-item validation only
        # permits its template text or registered allocations; never borrow it.
        self.assertNotEqual(first, 0x1000)
        self.catalog.update_record("items", 1, {"description": "{0xBB}BC"})
        self.assertEqual(self.rom.pointer(self.catalog._description_at("items", 1)), first)
        self.assertEqual(len(self.rom.allocations), 1)
        self.catalog.update_record("abilities", 10, {"description": "BC"})
        second = self.rom.pointer(self.catalog._description_at("abilities", 10))
        self.assertNotIn(second, (first, first + 1))
        self.assertEqual(len(self.rom.allocations), 2)
        self.catalog.update_record("abilities", 11, {"description": "ABD"})
        self.assertEqual(len(self.rom.allocations), 3)
        self.assertEqual(self.catalog.validate(), [])

    def test_shared_description_failure_rolls_back_batch_and_cannot_leave_stale_reuse(self):
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        pointer = self.catalog._description_at("items", 1)
        write_pointer = self.rom.write_pointer

        def fail_item(at, target):
            if at == pointer:
                raise RomError("injected shared description pointer failure")
            return write_pointer(at, target)

        with self.assertRaisesRegex(RomError, "injected shared"):
            with self.rom.transaction("Two catalog records with exact text"):
                self.catalog.update_record("abilities", 9, {"description": "共同文本"})
                with patch.object(self.rom, "write_pointer", side_effect=fail_item):
                    self.catalog.update_record("items", 1, {"description": "共同文本", "price": 77})
        self.assertEqual(self.rom.data, self.rom.source)
        self.assertEqual(self.rom.allocations, [])
        self.assertEqual(self.rom.history, [])
        self.catalog.update_record("items", 1, {"description": "共同文本"})
        self.catalog.update_record("abilities", 9, {"description": "共同文本"})
        self.assertEqual(len(self.rom.allocations), 1)
        self.assertEqual(self.catalog.validate(), [])

    def test_dex_suffix_sharing_and_existing_region_overlap(self):
        data = bytearray(self.fixture)
        struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, GBA_BASE + 0x1001)
        self.rom = RomImage(data)
        self.rom.authorize(0x1000, 0x1004, "UE55 dex description")
        self.adapter = SimpleNamespace(rom=self.rom, id="ultimate-emerald-55")
        self.catalog = CatalogManager(self.rom, self.adapter)
        self.assertEqual([issue for issue in self.rom.validate() if issue["severity"] == "error"], [])
        with self.assertRaisesRegex(RomError, "approved free"):
            self.catalog.update_record("abilities", 9, {"description": "X"})
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        self.catalog.update_record("abilities", 9, {"description": "X"})
        self.assertEqual(self.rom.read(0x1000, 4), encode_text("ABC"))

    def test_unique_description_in_place_and_validation(self):
        data = bytearray(self.fixture)
        data[0x2100:0x2104] = encode_text("XYZ")
        struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, GBA_BASE + 0x2100)
        self.load(data)
        self.catalog.update_record("abilities", 9, {"description": "AB"})
        self.assertEqual(self.rom.pointer(ABILITY_DESCRIPTIONS_OFFSET + 9 * 4), 0x2100)
        self.assertEqual(self.catalog.validate(), [])
        self.rom.undo()
        for at, raw, expected in [(ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, struct.pack("<I", 0x02000000), "pointer"),
                                  (ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, struct.pack("<I", GBA_BASE + 0x2101), "verified source"),
                                  (ITEM_OFFSET + ITEM_STRIDE + 28, b"\x00", "Read-only"),
                                  (ITEM_OFFSET + ITEM_STRIDE + 26, b"\xff", "pocket"),
                                  (ABILITY_NAMES_OFFSET + 9 * 13, b"\x01" * 13, "terminator")]:
            with self.subTest(offset=at):
                self.rom.write(at, raw)
                self.assertTrue(any(expected in issue["message"] for issue in self.catalog.validate()))
                self.rom.undo()

    def test_catalog_edit_preserves_text_shared_by_last_packed_dex_entry(self):
        data = bytearray(self.fixture)
        data[0x2100:0x2104] = encode_text("XYZ")
        struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, GBA_BASE + 0x2100)
        for index in range(1026):
            struct.pack_into("<I", data, 0x5000 + index * 28 + 16,
                             GBA_BASE + (0x2100 if index == 1025 else 0x1000))
        self.load(data)
        self.adapter.tables = {"dex": {"offset": 0x5000, "stride": 28, "count": 1026}}
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        self.catalog.update_record("abilities", 9, {"description": "X"})
        self.assertEqual(self.rom.read(0x2100, 4), encode_text("XYZ"))
        self.assertEqual(self.catalog.get_record("abilities", 9)["description"], "X")
        self.assertNotEqual(self.rom.pointer(ABILITY_DESCRIPTIONS_OFFSET + 9 * 4), 0x2100)

    def test_native_missing_descriptions_preserved_and_repaired(self):
        data = bytearray(self.fixture)
        struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + 257 * 4, 0x00114514)
        struct.pack_into("<I", data, ITEM_OFFSET + 377 * ITEM_STRIDE + 20, 0)
        self.load(data)
        self.assertEqual(self.catalog.get_record("abilities", 257)["description"], "")
        self.assertEqual(self.catalog.get_record("items", 377)["description"], "")
        self.assertEqual(self.catalog.validate(), [])
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        self.catalog.update_record("abilities", 257, {"description": "测试说明"})
        self.assertEqual(self.catalog.get_record("abilities", 257)["description"], "测试说明")
        self.assertEqual(self.catalog.validate(), [])
        self.rom.undo()
        self.assertEqual(self.rom.data, self.rom.source)
        self.rom.write(ABILITY_DESCRIPTIONS_OFFSET + 257 * 4, b"\x15\x45\x11\x00")
        self.assertTrue(self.catalog.validate())

    def test_reserved_sentinels_and_bad_inputs(self):
        for table in self.catalog.tables:
            with self.assertRaisesRegex(RomError, "reserved"):
                self.catalog.update_record(table, 0, {"name": "测试"})
        for table, index, fields in [("items", -1, {}), ("items", 800, {}), ("abilities", 342, {}),
                                      ("abilities", 1, []), ("items", 1, {"description": "X" * 4096})]:
            with self.subTest(table=table, index=index), self.assertRaises(RomError):
                self.catalog.update_record(table, index, fields)
        self.assertEqual(self.rom.history, [])

    def test_verified_item_800_activation_edits_undo_and_callback_guard(self):
        at = ITEM_OFFSET + ITEM_COUNT * ITEM_STRIDE
        template = bytearray(self.rom.source[ITEM_OFFSET + 181 * ITEM_STRIDE:ITEM_OFFSET + 182 * ITEM_STRIDE])
        template[:14] = encode_text("新道具", 14)
        struct.pack_into("<H", template, 14, ITEM_COUNT)
        with self.assertRaisesRegex(RomError, "initialized"):
            self.catalog.activate_item_slot()
        self.rom.authorize(at, at + ITEM_STRIDE, "UE55 verified addition manager slot")
        self.rom.write(at, template)
        self.assertEqual(self.catalog.get_record("items", 800)["price"], 1200)
        self.assertEqual(len(self.catalog.records("items")), 801)
        self.assertEqual(self.catalog.validate(), [])
        self.catalog.update_record("items", 800, {"name": "新道具", "price": 456})
        self.assertEqual(self.catalog.get_record("items", 800)["name"], "新道具")
        with self.assertRaisesRegex(RomError, "nonempty"):
            self.catalog.update_record("items", 800, {"name": ""})
        self.rom.write(at + 28, b"\x00")
        self.assertTrue(any("Read-only" in issue["message"] for issue in self.catalog.validate()))
        self.rom.undo()
        self.rom.undo()
        self.rom.undo()
        self.assertEqual(len(self.catalog.records("items")), 800)
        self.assertEqual(self.rom.data, self.rom.source)
        self.rom.redo()
        self.assertEqual(self.catalog.get_record("items", 800)["price"], 1200)

    def test_recognized_mochi_accepts_only_its_medicine_callback(self):
        from gba_tool.mochi import CALLBACK
        at = ITEM_OFFSET + ITEM_COUNT * ITEM_STRIDE
        template = bytearray(self.rom.source[ITEM_OFFSET + 181 * ITEM_STRIDE:ITEM_OFFSET + 182 * ITEM_STRIDE])
        template[:14] = encode_text("粘糕", 14)
        struct.pack_into("<H", template, 14, ITEM_COUNT)
        template[27] = 1
        struct.pack_into("<I", template, 28, CALLBACK)
        self.rom.authorize(at, at + ITEM_STRIDE, "Test appended medicine")
        self.rom.write(at, template)
        with patch("gba_tool.mochi.recognized", return_value=True):
            self.assertEqual(self.catalog.validate(), [])
            self.rom.write(at + 28, b"\0")
            self.assertTrue(any("callback" in issue["message"] for issue in self.catalog.validate()))
            self.rom.undo()
        self.assertTrue(any("template 181" in issue["message"] for issue in self.catalog.validate()))

    def test_clear_amulet_requires_recognized_installed_code(self):
        from gba_tool import clear_amulet
        data = bytearray(self.fixture)
        struct.pack_into('<I', data, 0xD7490, GBA_BASE + ITEM_OFFSET)
        self.load(data)
        start = ITEM_OFFSET + ITEM_COUNT * ITEM_STRIDE
        end = ITEM_OFFSET + (clear_amulet.ITEM + 1) * ITEM_STRIDE
        self.rom.authorize(start, end, 'Test expanded item records')
        self.rom.authorize(clear_amulet.HOOK, clear_amulet.HOOK + 8, 'Test Clear Amulet hook')
        self.rom.add_free_range(0x3000, 0x3100, fill=0)
        template = self.rom.source[ITEM_OFFSET + 181 * ITEM_STRIDE:ITEM_OFFSET + 182 * ITEM_STRIDE]
        for ident in range(ITEM_COUNT, clear_amulet.ITEM + 1):
            row = bytearray(template)
            row[:14] = encode_text('清净坠饰' if ident == clear_amulet.ITEM else '新道具', 14)
            struct.pack_into('<H', row, 14, ident)
            if ident == clear_amulet.ITEM:
                row[18] = clear_amulet.EFFECT
            self.rom.write(ITEM_OFFSET + ident * ITEM_STRIDE, row)
        target = self.rom.allocate(len(clear_amulet.code()), 4)
        self.rom.write(target, clear_amulet.code())
        self.rom.write(clear_amulet.HOOK, clear_amulet.hook(target))
        with patch.object(clear_amulet, 'VERIFIED_SHA256', self.rom.sha256):
            self.assertTrue(clear_amulet.recognized(self.rom, clear_amulet.ITEM))
            self.assertEqual(self.catalog.validate(), [])
            self.catalog.update_record('items', clear_amulet.ITEM, {'hold_effect': clear_amulet.EFFECT})
            with self.assertRaisesRegex(RomError, 'template 181'):
                self.catalog.update_record('items', clear_amulet.ITEM - 1, {'hold_effect': clear_amulet.EFFECT})
            self.rom.write(target, b'\x00')
            self.assertFalse(clear_amulet.recognized(self.rom, clear_amulet.ITEM))
            self.assertTrue(any('items[835]' in issue['message'] and 'template 181' in issue['message']
                                for issue in self.catalog.validate()))
            with self.assertRaisesRegex(RomError, 'template 181'):
                self.catalog.update_record('items', clear_amulet.ITEM, {'hold_effect': clear_amulet.EFFECT})

    def test_loaded_dice_requires_recognized_installed_code(self):
        from gba_tool import loaded_dice
        data = bytearray(self.fixture)
        struct.pack_into('<I', data, 0xD7490, GBA_BASE + ITEM_OFFSET)
        self.load(data)
        self.rom.authorize(ITEM_OFFSET + ITEM_COUNT * ITEM_STRIDE,
                           ITEM_OFFSET + (loaded_dice.ITEM + 1) * ITEM_STRIDE, 'Test item records')
        self.rom.authorize(loaded_dice.HOOK, loaded_dice.HOOK + 4, 'Test hook')
        self.rom.add_free_range(loaded_dice.TARGET, loaded_dice.TARGET + 64, fill=0)
        self.rom.add_free_range(0x1f00700, 0x1f00740, fill=0)
        template = self.rom.source[ITEM_OFFSET + 181 * ITEM_STRIDE:ITEM_OFFSET + 182 * ITEM_STRIDE]
        for ident in range(ITEM_COUNT, loaded_dice.ITEM + 1):
            row = bytearray(template)
            row[:14] = encode_text('机变骰子' if ident == loaded_dice.ITEM else '新道具', 14)
            struct.pack_into('<H', row, 14, ident)
            if ident == loaded_dice.ITEM:
                row[18] = loaded_dice.EFFECT
            self.rom.write(ITEM_OFFSET + ident * ITEM_STRIDE, row)
        target = self.rom.allocate(len(loaded_dice.entry()), 4, at=loaded_dice.TARGET)
        near = self.rom.allocate(12, 4, at=0x1f00700)
        self.rom.write(target, loaded_dice.entry())
        self.rom.write(near, loaded_dice.veneer(GBA_BASE + target))
        self.rom.write(loaded_dice.HOOK, loaded_dice._bl(GBA_BASE + loaded_dice.HOOK, GBA_BASE + near))
        with patch.object(loaded_dice, 'VERIFIED_SHA256', self.rom.sha256):
            self.assertTrue(loaded_dice.recognized(self.rom, loaded_dice.ITEM))
            self.assertEqual(self.catalog.validate(), [])
            self.catalog.update_record('items', loaded_dice.ITEM, {'hold_effect': loaded_dice.EFFECT})
            with self.assertRaisesRegex(RomError, 'template 181'):
                self.catalog.update_record('items', loaded_dice.ITEM - 1, {'hold_effect': loaded_dice.EFFECT})
            self.rom.write(target, b'\x00')
            self.assertFalse(loaded_dice.recognized(self.rom, loaded_dice.ITEM))
            self.assertTrue(any('items[839]' in issue['message'] for issue in self.catalog.validate()))

    def test_item_addition_manager_and_catalog_joint_edit_undo_redo(self):
        import gba_tool.item_addition as addition
        data = bytearray(self.fixture)
        for at, expected in addition.EVIDENCE:
            raw = bytes.fromhex(expected)
            data[at:at + len(raw)] = raw
        for at in addition.ICON_REFERENCES:
            struct.pack_into("<I", data, at, GBA_BASE + addition.ICON_TABLE)
        at = ITEM_OFFSET + ITEM_COUNT * ITEM_STRIDE
        data[at:at + ITEM_STRIDE] = bytes(ITEM_STRIDE)
        data[at:at + 14] = encode_text("New Item", 14)
        data[ITEM_OFFSET + 181 * ITEM_STRIDE + 18] = 24
        self.load(data)
        with patch.object(addition, "VERIFIED_SHA256", self.rom.sha256):
            manager = addition.ItemAddition(self.rom, self.adapter)
        self.rom.add_free_range(0x4000, 0x7000, fill=0)
        manager.add_item(181, {"name": "新训练器", "price": 123, "description": "新道具说明"})
        self.assertEqual(self.catalog.get_record("items", 800)["name"], "新训练器")
        self.assertEqual(self.catalog.tables["items"]["count"], 801)
        self.assertEqual(self.catalog.validate(), [])
        self.assertEqual(manager.validate(), [])

        self.catalog.update_record("items", 800, {"name": "训练装置", "price": 456, "hold_param": 30, "description": "说明"})
        self.assertEqual(self.catalog.validate(), [])
        self.assertEqual(manager.validate(), [])
        before = self.rom.data
        for fields in [{"hold_effect": 22}, {"hold_effect": 80}, {"pocket": 2}, {"item_type": 1}]:
            with self.subTest(fields=fields), self.assertRaisesRegex(RomError, "template 181"):
                self.catalog.update_record("items", 800, fields)
            self.assertEqual(self.rom.data, before)
        self.catalog.update_record("items", 800, {"hold_effect": 0})
        self.assertEqual(self.catalog.get_record("items", 800)["hold_effect"], 0)
        self.assertEqual(manager.validate(), [])
        self.rom.undo()
        self.rom.undo()
        self.rom.undo()
        self.assertEqual(len(self.catalog.records("items")), 800)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(self.rom.data, self.rom.source)
        self.rom.redo()
        self.rom.redo()
        self.assertEqual(self.catalog.get_record("items", 800)["price"], 456)
        self.assertEqual(self.catalog.validate(), [])
        self.assertEqual(manager.validate(), [])

    def test_move_editor_protects_shared_ability_description(self):
        data = bytearray(self.fixture)
        data[EGG_OFFSET:EGG_OFFSET + 2] = b"\xff\xff"
        data[0x2100:0x2104] = encode_text("GHI")
        data[0x2200:0x2204] = encode_text("ABC")
        for i in range(937):
            struct.pack_into("<I", data, MOVE_DESCRIPTION_OFFSET + i * 4, GBA_BASE + (0x2200 if i == 0 else 0x2100))
        struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, GBA_BASE + 0x2200)
        self.rom = RomImage(data)
        with patch("gba_tool.adapters.ULTIMATE_SHA256", self.rom.sha256), patch.dict(ADAPTERS, {self.rom.sha256: UltimateEmerald55Adapter}):
            adapter = detect_adapter(self.rom)
        with self.assertRaisesRegex(RomError, "approved free"):
            adapter.update_record("moves", 1, {"description": "X"})
        self.assertEqual(self.rom.data, self.rom.source)
        self.rom.add_free_range(0x3000, 0x4000, fill=0)
        adapter.update_record("moves", 1, {"description": "X"})
        self.assertEqual(adapter.get_record("moves", 1)["description"], "X")
        self.assertEqual(adapter.get_record("abilities", 9)["description"], "ABC")
        self.assertEqual(adapter.catalogs.validate(), [])

    def test_catalog_edit_protects_appended_move_in_relocated_description_table(self):
        data = bytearray(self.fixture)
        data[0x2100:0x2104] = encode_text("ABC")
        struct.pack_into("<I", data, ABILITY_DESCRIPTIONS_OFFSET + 9 * 4, GBA_BASE + 0x2100)
        self.load(data)
        self.rom.add_free_range(0x8000, 0x8000 + 938 * 4, fill=0)
        target = self.rom.allocate(938 * 4)
        self.rom.write(target, struct.pack("<938I", *([GBA_BASE + 0x1000] * 937 + [GBA_BASE + 0x2100])))
        self.adapter.move_count = 939
        self.adapter.move_offset = lambda key: target if key == "descriptions" else None
        before = self.rom.data
        with self.assertRaisesRegex(RomError, "approved free"):
            self.catalog.update_record("abilities", 9, {"description": "X"})
        self.assertEqual(self.rom.data, before)
        self.rom.add_free_range(0xA000, 0xA100, fill=0)
        self.catalog.update_record("abilities", 9, {"description": "X"})
        self.assertEqual(self.catalog.get_record("abilities", 9)["description"], "X")
        self.assertEqual(self.rom.pointer(target + 937 * 4), 0x2100)
        self.assertEqual(self.rom.read(0x2100, 4), encode_text("ABC"))
        self.assertEqual(self.catalog.validate(), [])

    def test_added_ability_uses_relocated_catalog_original_baselines_and_shared_text(self):
        data = bytearray(self.fixture)
        data[0x2100:0x2104] = encode_text("ABC")
        struct.pack_into("<I", data, ITEM_OFFSET + ITEM_STRIDE + 20, GBA_BASE + 0x2100)
        self.load(data)
        self.rom.add_free_range(0x4000, 0x8000, fill=0)
        layout = {"names": ABILITY_NAMES_OFFSET, "descriptions": ABILITY_DESCRIPTIONS_OFFSET}
        self.adapter.ability_count = ABILITY_COUNT
        self.adapter.ability_offset = lambda key: layout[key]
        with self.rom.transaction("Synthetic verified native ability extension"):
            names = self.rom.allocate((ABILITY_COUNT + 1) * 13)
            self.rom.write(names, self.rom.source[ABILITY_NAMES_OFFSET:ABILITY_NAMES_OFFSET + ABILITY_COUNT * 13] + encode_text("土食", 13))
            pointers = self.rom.allocate((ABILITY_COUNT + 1) * 4)
            self.rom.write(pointers, self.rom.source[ABILITY_DESCRIPTIONS_OFFSET:ABILITY_DESCRIPTIONS_OFFSET + ABILITY_COUNT * 4] + struct.pack("<I", GBA_BASE + 0x2100))
        layout.update(names=names, descriptions=pointers)
        self.adapter.ability_count = ABILITY_COUNT + 1
        self.assertEqual(self.catalog.get_record("abilities", 342), {"id": 342, "name": "土食", "description": "ABC"})
        self.assertEqual(len(self.catalog.records("abilities")), 343)
        self.assertEqual(self.catalog.get_record("abilities", 9)["name"], "静电")
        self.assertEqual(self.catalog.validate(), [])
        self.catalog.update_record("items", 1, {"description": "X"})
        self.assertNotEqual(self.rom.pointer(ITEM_OFFSET + ITEM_STRIDE + 20), 0x2100)
        self.assertEqual(self.catalog.get_record("abilities", 342)["description"], "ABC")
        self.catalog.update_record("abilities", 342, {"name": "新土食", "description": "地面招式无效"})
        self.assertEqual(self.catalog.get_record("abilities", 342)["name"], "新土食")
        self.assertEqual(self.catalog.validate(), [])
        for name in ("", "  "):
            with self.subTest(name=name), self.assertRaisesRegex(RomError, "nonempty"):
                self.catalog.update_record("abilities", 342, {"name": name})
        self.rom.write(names + 342 * 13, encode_text("", 13))
        self.assertTrue(any("nonempty" in issue["message"] for issue in self.catalog.validate()))
        self.rom.undo()
        with self.assertRaisesRegex(RomError, "reserved"):
            self.catalog.update_record("abilities", 0, {"name": "零"})
        self.rom.write(names + 342 * 13, b"\x01" * 13)
        self.assertTrue(any("terminator" in issue["message"] for issue in self.catalog.validate()))
        self.rom.undo()
        self.rom.undo()
        self.rom.undo()
        self.rom.undo()
        self.adapter.ability_count = ABILITY_COUNT
        layout.update(names=ABILITY_NAMES_OFFSET, descriptions=ABILITY_DESCRIPTIONS_OFFSET)
        self.assertEqual(len(self.catalog.records("abilities")), 342)
        self.assertEqual(self.rom.data, self.rom.source)
        self.assertEqual(self.catalog.validate(), [])
        self.rom.redo()
        self.adapter.ability_count = ABILITY_COUNT + 1
        layout.update(names=names, descriptions=pointers)
        self.rom.redo()
        self.rom.redo()
        self.assertEqual(self.catalog.get_record("abilities", 342)["name"], "新土食")
        self.assertEqual(self.catalog.validate(), [])

    def test_added_ability_requires_verified_count_and_relocated_layout(self):
        self.adapter.ability_count = 343
        with self.assertRaisesRegex(RomError, "relocated"):
            self.catalog.get_record("abilities", 342)
        self.adapter.ability_count = 344
        self.assertTrue(any("count" in issue["message"] for issue in self.catalog.validate()))


class RealCatalogTests(unittest.TestCase):
    def test_appended_items_share_only_allocated_text_and_keep_native_validation(self):
        from gba_tool.capacity import apply as grow_capacity
        from gba_tool.project import Project
        source = verified_rom_path()
        if source is None:
            self.skipTest("Local proprietary ROM is not distributed")
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(source, Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY appended-item text arena; no gameplay safety inference")
            grow_capacity(project, {"items": 2})
            before = len(project.rom.allocations)
            payload = "B" * 300
            project.adapter.update_record("items", 800, {"description": payload})
            project.adapter.update_record("items", 801, {"description": payload})
            first = project.adapter.catalogs._description_at("items", 800)
            second = project.adapter.catalogs._description_at("items", 801)
            self.assertEqual(project.rom.pointer(first), project.rom.pointer(second))
            self.assertEqual(len(project.rom.allocations), before + 1)
            self.assertEqual(project.item_addition.validate(), [])
            project.adapter.update_record("items", 801, {"description": "C"})
            self.assertNotEqual(project.rom.pointer(first), project.rom.pointer(second))
            self.assertEqual(project.adapter.get_record("items", 800)["description"], payload)
            self.assertEqual(project.item_addition.validate(), [])
            self.assertEqual([row for row in project.validate() if row["severity"] == "error"], [])

    def test_description_reuse_save_reopen_and_copy_on_write(self):
        from gba_tool.project import Project
        source = verified_rom_path()
        if source is None:
            self.skipTest("Local proprietary ROM is not distributed")
        source_bytes = source.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(source, Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY catalog text arena; no gameplay safety inference")
            text = "A" * 300
            project.adapter.update_record("abilities", 9, {"description": text})
            first = project.adapter.catalogs._description_at("abilities", 9)
            project.adapter.update_record("items", 13, {"description": text})
            second = project.adapter.catalogs._description_at("items", 13)
            self.assertEqual(project.rom.pointer(first), project.rom.pointer(second))
            self.assertEqual(len(project.rom.allocations), 1)
            self.assertEqual([row for row in project.validate() if row["severity"] == "error"], [])
            expected = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, expected)
            self.assertEqual(reopened.rom.pointer(first), reopened.rom.pointer(second))
            # A later edit in a fresh manager must detect sharing without relying
            # on any cache persisted by the previous process.
            reopened.adapter.update_record("items", 13, {"description": "short"})
            self.assertEqual(reopened.adapter.get_record("items", 13)["description"], "short")
            self.assertEqual(reopened.adapter.get_record("abilities", 9)["description"], text)
            self.assertNotEqual(reopened.rom.pointer(first), reopened.rom.pointer(second))
            self.assertEqual([row for row in reopened.validate() if row["severity"] == "error"], [])
            changed = reopened.rom.data
            reopened.save()
            again = Project.open(project.directory)
            self.assertEqual(again.rom.data, changed)
            again.rom.undo()
            self.assertEqual(again.rom.data, expected)
            again.rom.redo()
            self.assertEqual(again.rom.data, changed)
        self.assertEqual(source.read_bytes(), source_bytes)

    def test_verified_rom_all_records_and_atomic_edits(self):
        root = Path(__file__).resolve().parents[1]
        path = verified_rom_path()
        if path is None:
            self.skipTest("Local proprietary ROM is not distributed")
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != ULTIMATE_SHA256:
            self.skipTest("Local ROM fingerprint differs")
        rom = RomImage(source)
        adapter = detect_adapter(rom)
        catalog = getattr(adapter, "catalogs", None) or CatalogManager(rom, adapter)
        self.assertEqual(catalog.get_record("abilities", 9)["name"], "静电")
        self.assertEqual(catalog.get_record("abilities", 65)["name"], "茂盛")
        self.assertEqual(catalog.get_record("items", 1)["name"], "大师球")
        for table in catalog.tables:
            for record in catalog.records(table):
                catalog.update_record(table, record["id"], record)
        self.assertEqual(rom.data, source)
        self.assertFalse(catalog.validate())
        self.assertFalse([issue for issue in rom.validate() if issue["severity"] == "error"])
        catalog.update_record("abilities", 9, {"name": "测试特性"})
        catalog.update_record("items", 13, {"name": "测试伤药", "price": 1234})
        self.assertFalse(catalog.validate())
        self.assertEqual(catalog.get_record("items", 13)["price"], 1234)
        rom.undo()
        rom.undo()
        self.assertEqual(rom.data, source)
        self.assertEqual(path.read_bytes(), source)


if __name__ == "__main__":
    unittest.main()
