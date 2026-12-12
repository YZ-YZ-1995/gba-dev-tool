import hashlib
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import (ADAPTERS, EGG_OFFSET, EGG_WORDS, MOVE_DESCRIPTION_OFFSET, ULTIMATE_SHA256,
                               UltimateEmerald55Adapter, decode_text, detect_adapter, encode_text)
from gba_tool.move_addition import DESCRIPTION_REFERENCES
from gba_tool import native_next102_items
from gba_tool.rom import GBA_BASE, RomError, RomImage


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = bytearray(0x2000000)
        item_entry = native_next102_items.ENTRY
        data[item_entry:item_entry + len(native_next102_items.ENTRY_BYTES)] = native_next102_items.ENTRY_BYTES
        for offset, count, stride in [(0xF2B790, 1200, 11), (0x1D3022C, 938, 13)]:
            for i in range(count):
                data[offset + i * stride] = 255
        data[EGG_OFFSET:EGG_OFFSET + 2] = b"\xff\xff"
        for i in range(128):
            struct.pack_into("<H", data, 0x1E0FE80 + i * 2, 1)
        for i in range(127):
            struct.pack_into("<H", data, 0xFD80B8 + i * 2, 1)
        data[0x380] = 255
        for i in range(906):
            data[0x1250000 + i * 32] = 255
            struct.pack_into("<I", data, 0x1250000 + i * 32 + 16, 0x08000380)
        data[0x390] = 255
        for pointer in DESCRIPTION_REFERENCES:
            struct.pack_into("<I", data, pointer, GBA_BASE + MOVE_DESCRIPTION_OFFSET)
        for i in range(937):
            struct.pack_into("<I", data, MOVE_DESCRIPTION_OFFSET + i * 4, 0x08000390)
        cls.fixture = bytes(data)
        cls.fingerprint = hashlib.sha256(cls.fixture).hexdigest()

    def setUp(self):
        self.load_fixture(self.fixture)

    def load_fixture(self, data):
        self.rom = RomImage(data)
        fingerprint = hashlib.sha256(self.rom.source).hexdigest()
        with patch("gba_tool.adapters.ULTIMATE_SHA256", fingerprint), patch.dict(ADAPTERS, {fingerprint: UltimateEmerald55Adapter}):
            self.adapter = detect_adapter(self.rom)

    def test_unknown_fingerprint_does_not_authorize_writes(self):
        rom = RomImage(bytes(192))
        with self.assertRaisesRegex(RomError, "未通过写入授权"):
            detect_adapter(rom)
        self.assertEqual(rom.regions, [])

    def test_chinese_codec_and_bounds(self):
        self.assertEqual(decode_text(bytes.fromhex("09860d4410a7110bff")), "妙蛙种子")
        self.assertEqual(decode_text(encode_text("皮卡丘 A9", 16)), "皮卡丘 A9")
        self.assertEqual(encode_text(decode_text(b"\x18\xff")), b"\x18\xff")
        with self.assertRaises(RomError):
            encode_text("皮卡丘", 6)
        with self.assertRaises(RomError):
            encode_text("🐉")

    def test_species_edits_are_atomic_and_undoable(self):
        before = self.adapter.get_record("species", 25)
        self.adapter.update_record("species", 25, {"name": "皮卡丘", "stats": [35, 55, 40, 90, 50, 50], "abilities": [9, 9, 31]})
        self.assertEqual(self.adapter.get_record("species", 25)["name"], "皮卡丘")
        self.assertEqual(len(self.rom.history), 1)
        self.rom.undo()
        self.assertEqual(self.adapter.get_record("species", 25), before)
        with self.assertRaises(RomError):
            self.adapter.update_record("species", 25, {"name": "皮卡丘", "stats": [256] * 6})
        self.assertEqual(self.adapter.get_record("species", 25), before)

    def test_move_preserves_unknown_bytes_and_rejects_invalid_fields(self):
        at = 0x1D863B9 + 12
        self.rom.write(at + 9, b"\xa7\x00\xb6")
        self.adapter.update_record("moves", 1, {"power": 80, "priority": -2, "category": 1})
        self.assertEqual(self.rom.read(at + 9, 3), b"\xa7\x01\xb6")
        self.assertEqual(self.adapter.get_record("moves", 1)["priority"], -2)
        with self.assertRaises(RomError):
            self.adapter.update_record("moves", 1, {"power": 90, "accuracy": 101})
        self.assertEqual(self.adapter.get_record("moves", 1)["power"], 80)
        with self.assertRaises(RomError):
            self.adapter.update_record("moves", 1, {"unverified_field": 1})

    def test_item_evolution_parameter_requires_an_existing_item(self):
        row = {"method": 7, "qualifier": 0, "parameter": 800, "target": 25, "auxiliary": 0}
        with self.assertRaisesRegex(RomError, "evolution item"):
            self.adapter.update_record("evolutions", 1, {"evolutions": [row]})
        self.assertEqual(self.rom.data, self.rom.source)
        row["parameter"] = 799
        self.adapter.update_record("evolutions", 1, {"evolutions": [row]})
        self.assertEqual(self.adapter.get_record("evolutions", 1)["evolutions"][0], row)

    def test_move_description_shared_copy_rollback_and_undo(self):
        data = bytearray(self.fixture)
        data[0x390:0x394] = encode_text("ABC")
        self.load_fixture(data)
        old = self.adapter.get_record("moves", 1)
        with self.assertRaisesRegex(RomError, "approved free"):
            self.adapter.update_record("moves", 1, {"name": "测试", "power": 90, "description": "DEF"})
        self.assertEqual(bytes(self.rom.data), self.rom.source)
        self.assertEqual(self.rom.history, [])
        self.rom.add_free_range(0x100, 0x300, fill=0)
        self.adapter.update_record("moves", 1, {"name": "测试", "power": 90, "description": "DEF"})
        self.assertEqual(self.adapter.get_record("moves", 1)["description"], "DEF")
        self.assertEqual(self.adapter.get_record("moves", 2)["description"], "ABC")
        self.assertNotEqual(self.rom.pointer(MOVE_DESCRIPTION_OFFSET), 0x390)
        self.assertEqual(self.adapter.validate(), [])
        self.assertEqual(len(self.rom.history), 1)
        self.rom.undo()
        self.assertEqual(self.adapter.get_record("moves", 1), old)
        self.assertEqual(self.rom.allocations, [])
        self.assertEqual(bytes(self.rom.data), self.rom.source)
        self.rom.redo()
        self.assertEqual(self.adapter.get_record("moves", 1)["description"], "DEF")

    def test_move_description_suffix_sharing_requires_copy(self):
        data = bytearray(self.fixture)
        data[0x3A0:0x3A4] = encode_text("ABC")
        struct.pack_into("<II", data, MOVE_DESCRIPTION_OFFSET, 0x080003A0, 0x080003A1)
        self.load_fixture(data)
        for index in (1, 2):
            with self.subTest(move=index):
                before = bytes(self.rom.data)
                with self.assertRaisesRegex(RomError, "approved free"):
                    self.adapter.update_record("moves", index, {"description": "X"})
                self.assertEqual(bytes(self.rom.data), before)
        self.rom.add_free_range(0x100, 0x300, fill=0)
        self.adapter.update_record("moves", 2, {"description": "X"})
        self.assertEqual(self.adapter.get_record("moves", 1)["description"], "ABC")
        self.assertEqual(self.adapter.get_record("moves", 2)["description"], "X")
        self.assertEqual(self.adapter.validate(), [])

    def test_move_description_unique_in_place_capacity_and_reserved_zero(self):
        data = bytearray(self.fixture)
        data[0x3A0:0x3A4] = encode_text("ABC")
        struct.pack_into("<I", data, MOVE_DESCRIPTION_OFFSET, 0x080003A0)
        self.load_fixture(data)
        self.adapter.update_record("moves", 1, {"description": "XY"})
        self.assertEqual(self.rom.pointer(MOVE_DESCRIPTION_OFFSET), 0x3A0)
        self.assertEqual(self.adapter.get_record("moves", 1)["description"], "XY")
        self.rom.undo()
        for value, message in [("ABCD", "approved free"), ("A" * 4096, "4096"), (123, "string")]:
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaisesRegex(RomError, message):
                    self.adapter.update_record("moves", 1, {"description": value})
                self.assertEqual(bytes(self.rom.data), self.rom.source)
        with self.assertRaisesRegex(RomError, "reserved"):
            self.adapter.update_record("moves", 0, {"description": "X"})
        self.assertEqual(self.adapter.get_record("moves", 0)["description"], "")
        self.adapter.update_record("moves", 0, {"description": ""})
        self.assertEqual(bytes(self.rom.data), self.rom.source)

    def test_move_description_raw_patch_pointer_and_terminator_validation(self):
        data = bytearray(self.fixture)
        data[0x3A0:0x3A4] = encode_text("ABC")
        struct.pack_into("<I", data, MOVE_DESCRIPTION_OFFSET, 0x080003A0)
        self.load_fixture(data)
        for at, payload, expected in [
            (MOVE_DESCRIPTION_OFFSET, struct.pack("<I", 0x02000000), "pointer"),
            (MOVE_DESCRIPTION_OFFSET, struct.pack("<I", 0x0800038F), "verified source/allocation"),
            (0x3A3, b"\x00", "terminator"),
        ]:
            with self.subTest(offset=hex(at)):
                self.rom.write(at, payload)
                before = bytes(self.rom.data)
                issues = self.adapter.validate()
                self.assertTrue(any("moves[1]" in item["message"] and expected in item["message"] for item in issues), issues)
                self.assertEqual(bytes(self.rom.data), before)
                self.rom.undo()
        self.assertEqual(self.adapter.validate(), [])
        with self.assertRaisesRegex(RomError, "outside verified"):
            self.rom.write(MOVE_DESCRIPTION_OFFSET + 937 * 4, b"\x01")
        data[0x3A4:0x3A8] = encode_text("DEF")
        struct.pack_into("<I", data, MOVE_DESCRIPTION_OFFSET + 4, 0x080003A4)
        self.load_fixture(data)
        self.rom.write(0x3A3, b"\x00")
        self.assertTrue(any("moves[1]" in item["message"] and "verified source/allocation" in item["message"]
                            for item in self.adapter.validate()))

    def test_eevee_ten_evolution_slots(self):
        rows = [{"method": 7, "qualifier": 0, "parameter": i + 1, "target": i + 1, "auxiliary": 0} for i in range(10)]
        self.adapter.update_record("evolutions", 133, {"evolutions": rows})
        self.assertEqual(self.adapter.get_record("evolutions", 133)["evolutions"], rows)
        self.assertEqual(self.rom.read(0xF387C0 + 133 * 40, 40), bytes(40))
        with self.assertRaises(RomError):
            self.adapter.update_record("evolutions", 1, {"evolutions": rows})

    def test_egg_insert_remove_and_capacity_guard(self):
        self.adapter.update_record("egg", 1, {"moves": [130, 80]})
        self.adapter.update_record("egg", 4, {"moves": [44]})
        self.assertEqual(self.adapter.get_record("egg", 1)["moves"], [130, 80])
        self.assertEqual(self.adapter.get_record("egg", 4)["moves"], [44])
        before = self.rom.read(EGG_OFFSET, EGG_WORDS * 2)
        with self.assertRaisesRegex(RomError, "at most 16"):
            self.adapter.update_record("egg", 1, {"moves": [1] * EGG_WORDS})
        self.assertEqual(self.rom.read(EGG_OFFSET, EGG_WORDS * 2), before)
        self.adapter.update_record("egg", 1, {"moves": []})
        self.assertEqual(self.adapter.get_record("egg", 1)["moves"], [])
        self.assertEqual(self.adapter.get_record("egg", 4)["moves"], [44])
        words = [value for species in range(1, 179) for value in [20000 + species, *([1] * 16)]]
        words.extend([65535] * (EGG_WORDS - len(words)))
        self.rom.write(EGG_OFFSET, struct.pack(f"<{EGG_WORDS}H", *words))
        before = self.rom.read(EGG_OFFSET, EGG_WORDS * 2)
        with self.assertRaisesRegex(RomError, "capacity"):
            self.adapter.update_record("egg", 999, {"moves": [1] * 16})
        self.assertEqual(self.rom.read(EGG_OFFSET, EGG_WORDS * 2), before)

    def test_tutor_bit_127_is_preserved(self):
        at = 0x1750000 + 16
        self.rom.write(at + 15, b"\x80")
        bits = [False] * 127
        bits[0] = bits[126] = True
        self.adapter.update_record("tutor", 1, {"compatible": bits})
        self.assertEqual(self.rom.read(at + 15, 1), b"\xc0")
        self.assertEqual(self.adapter.get_record("tutor", 1)["compatible"], bits)

    def test_dex_description_is_copy_on_write_and_atomic(self):
        old = self.adapter.get_record("dex", 1)
        with self.assertRaisesRegex(RomError, "approved free"):
            self.adapter.update_record("dex", 1, {"category": "种子", "description": "测试图鉴"})
        self.assertEqual(self.adapter.get_record("dex", 1), old)
        self.rom.add_free_range(0x100, 0x300, fill=0)
        self.adapter.update_record("dex", 1, {"category": "种子", "height": 7, "weight": 69, "description": "测试图鉴"})
        self.assertEqual(self.adapter.get_record("dex", 1)["description"], "测试图鉴")
        self.assertEqual(self.adapter.get_record("dex", 2)["description"], "")
        self.assertNotEqual(self.rom.pointer(0x1250000 + 32 + 16), 0x380)
        self.rom.undo()
        self.assertEqual(self.adapter.get_record("dex", 1), old)
        self.assertEqual(self.rom.allocations, [])

    def test_new_level_list_requires_explicit_free_range(self):
        rows = [{"move": 1, "level": 5}]
        with self.assertRaisesRegex(RomError, "approved free"):
            self.adapter.update_record("level_up", 1, {"moves": rows})
        self.assertEqual(self.adapter.get_record("level_up", 1)["moves"], [])
        with self.assertRaisesRegex(RomError, "0..100"):
            self.adapter.update_record("level_up", 1, {"moves": [{"move": 1, "level": 101}]})

    def test_shared_level_payload_uses_copy_on_write_and_undo(self):
        # The fixture's empty source range is explicitly approved for this test only.
        self.rom.add_free_range(0x100, 0x300, fill=0)
        self.adapter.update_record("level_up", 1, {"moves": [{"move": 1, "level": 5}]})
        first = self.rom.pointer(0x1D89518 + 4)
        self.assertEqual(self.rom.read(first + 3, 3), b"\x00\x00\xff")
        self.rom.write_pointer(0x1D89518 + 8, first)
        other = self.adapter.get_record("level_up", 2)
        self.adapter.update_record("level_up", 1, {"moves": [{"move": 2, "level": 6}]})
        self.assertNotEqual(self.rom.pointer(0x1D89518 + 4), first)
        self.assertEqual(self.adapter.get_record("level_up", 2), other)
        self.rom.undo()
        self.assertEqual(self.rom.pointer(0x1D89518 + 4), first)
        self.assertEqual(self.adapter.get_record("level_up", 1)["moves"], other["moves"])

    def test_synthetic_validation_and_reserved_clone(self):
        self.assertEqual(self.adapter.validate(), [])
        with self.assertRaisesRegex(RomError, "not fully verified"):
            self.adapter.clone_species(1, 412)
        with self.assertRaisesRegex(RomError, "reserved"):
            self.adapter.update_record("species", 412, {"stats": [100] * 6})
        with self.assertRaisesRegex(RomError, "reserved"):
            self.adapter.update_record("moves", 0, {"power": 100})

    def test_raw_patch_fields_cannot_bypass_editor_validation(self):
        for at, payload, text in [(0x1D863B9 + 12 + 3, b"\xff", "accuracy"),
                                  (0xF186E0 + 28 + 19, b"\xff", "growth"),
                                  (0xF186E0, b"\x01", "reserved"),
                                  (0xF186E0 + 412 * 28 + 22, b"\x01", "reserved"),
                                  (0x1D863B9 + 1, b"\x01", "reserved"),
                                  (0x1D863B9 + 12 + 9, b"\x01", "Undocumented"),
                                  (0xF2B790 + 11, bytes(11), "terminator")]:
            with self.subTest(address=hex(at)):
                self.rom.write(at, payload)
                history_length = len(self.rom.history)
                issues = self.adapter.validate()
                self.assertTrue(any(issue["severity"] == "error" and text in issue["message"] for issue in issues), issues)
                self.assertEqual(len(self.rom.history), history_length, "Validation must not write")
                self.rom.undo()
                self.assertEqual(self.adapter.validate(), [])

    def test_raw_patch_level_and_dex_pointer_bounds(self):
        self.rom.add_free_range(0x100, 0x300, fill=0)
        self.adapter.update_record("level_up", 1, {"moves": [{"move": 1, "level": 5}]})
        at = self.rom.pointer(0x1D89518 + 4)
        self.rom.write(at + 2, b"\xff")
        self.assertTrue(any("0..100" in issue["message"] for issue in self.adapter.validate()))
        self.rom.undo()
        self.rom.write(at + 3, b"\xff\xff")
        self.assertTrue(any("terminator" in issue["message"] for issue in self.adapter.validate()))
        self.rom.undo()
        self.rom.write_pointer(0x1250000 + 32 + 16, 0x37F)
        self.assertTrue(any("verified source/allocation" in issue["message"] for issue in self.adapter.validate()))
        self.rom.undo()
        self.assertEqual(self.adapter.validate(), [])


class LocalRomSmokeTests(unittest.TestCase):
    def test_verified_local_rom_read_modify_undo(self):
        found = verified_rom_path()
        if found is None:
            self.skipTest("Exact local ROM unavailable; no copyrighted ROM fixture is bundled")
        source = found.read_bytes()
        rom = RomImage(source)
        adapter = detect_adapter(rom)
        self.assertEqual(adapter.get_record("species", 1)["name"], "妙蛙种子")
        self.assertEqual(adapter.get_record("species", 25)["name"], "皮卡丘")
        self.assertEqual(adapter.get_record("egg", 1)["moves"], [130, 80, 174, 275, 267, 92])
        self.assertEqual(adapter.species_dex_number(1), 1)
        self.assertEqual(adapter.get_record("dex", 1)["category"], "种子")
        self.assertEqual(rom.pointer(0x703F0), EGG_OFFSET)
        self.assertEqual(rom.pointer(0x70468), EGG_OFFSET)
        findings = adapter.validate()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "warning")
        self.assertIn("egg[339]", findings[0]["message"])
        for table in adapter.tables:
            for record in adapter.records(table):
                adapter.update_record(table, record["id"], record)
        self.assertEqual(bytes(rom.data), source, "Importing unchanged records must preserve bytes")
        original = adapter.get_record("species", 25)
        adapter.update_record("species", 25, {"stats": [100, 55, 40, 90, 50, 50]})
        self.assertEqual(adapter.get_record("species", 25)["stats"][0], 100)
        rom.undo()
        self.assertEqual(adapter.get_record("species", 25), original)
        self.assertEqual(bytes(rom.data), source)
        self.assertEqual(len(adapter._move_description_source), 937)
        self.assertEqual(len(set(adapter._move_description_source.values())), 845)
        self.assertEqual(rom.pointer(0x1C3EFC), MOVE_DESCRIPTION_OFFSET)
        self.assertEqual(rom.pointer(0x1D2AC8), MOVE_DESCRIPTION_OFFSET)
        original_move = adapter.get_record("moves", 1)
        move_pointer = rom.pointer(MOVE_DESCRIPTION_OFFSET)
        adapter.update_record("moves", 1, {"description": "测试招式"})
        self.assertEqual(adapter.get_record("moves", 1)["description"], "测试招式")
        self.assertEqual(rom.pointer(MOVE_DESCRIPTION_OFFSET), move_pointer)
        rom.undo()
        self.assertEqual(adapter.get_record("moves", 1), original_move)
        self.assertEqual(bytes(rom.data), source)
        original_dex = adapter.get_record("dex", 1)
        original_pointer = rom.pointer(0x1250000 + 32 + 16)
        adapter.update_record("dex", 1, {"description": "测试图鉴"})
        self.assertEqual(adapter.get_record("dex", 1)["description"], "测试图鉴")
        self.assertEqual(rom.pointer(0x1250000 + 32 + 16), original_pointer)
        rom.undo()
        self.assertEqual(adapter.get_record("dex", 1), original_dex)
        self.assertEqual(bytes(rom.data), source)
        original_levels = adapter.get_record("level_up", 1)
        levels_pointer = rom.pointer(0x1D89518 + 4)
        adapter.update_record("level_up", 1, {"moves": [{"move": 84, "level": 5}]})
        self.assertEqual(adapter.get_record("level_up", 1)["moves"], [{"move": 84, "level": 5}])
        self.assertEqual(rom.read(levels_pointer + 3, 3), b"\x00\x00\xff")
        rom.undo()
        self.assertEqual(adapter.get_record("level_up", 1), original_levels)
        self.assertEqual(bytes(rom.data), source)


if __name__ == "__main__":
    unittest.main()
