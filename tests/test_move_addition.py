import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import decode_text, encode_text
import gba_tool.move_addition as module
from gba_tool.move_addition import MoveAddition
from gba_tool.rom import GBA_BASE, RomError, RomImage


class MoveAdditionTests(unittest.TestCase):
    def manager(self):
        data = bytearray(b"\xff" * 0x2000000)
        for at, expected in module.EVIDENCE:
            data[at:at + len(bytes.fromhex(expected))] = bytes.fromhex(expected)
        data[module.SLICING_TABLE:module.SLICING_TABLE + 40] = struct.pack("<20H", *module.SLICING_MOVES, 65535)
        # Synthetic literals exercise the complete verified reference inventory.
        refs = {"stats": [0x1CC] + [0x4000 + i * 8 for i in range(270)],
                "names": [0x148] + [0x6000 + i * 8 for i in range(56)],
                "descriptions": list(module.DESCRIPTION_REFERENCES)}
        for table, original in (("stats", module.STATS), ("names", module.NAMES), ("descriptions", module.DESCRIPTIONS)):
            for at in refs[table]:
                struct.pack_into("<I", data, at, GBA_BASE + original)
        for at in module.PP_REFERENCES:
            struct.pack_into("<I", data, at, GBA_BASE + module.STATS + 4)
        data[module.STATS:module.STATS + 938 * 12] = bytes(938 * 12)
        data[module.NAMES:module.NAMES + 938 * 13] = encode_text("测试", 13) * 938
        row = bytes((0, 40, 0, 100, 35, 0, 0, 0, 0x33, 0, 0, 0))
        data[module.STATS + 12:module.STATS + 24] = row
        slash = bytes((0, 70, 0, 100, 20, 0, 0, 0, 0x73, 0, 0, 9))
        data[module.STATS + 163 * 12:module.STATS + 164 * 12] = slash
        data[module.DESCRIPTIONS:module.DESCRIPTIONS + 937 * 4] = struct.pack("<I", GBA_BASE + 0x800) * 937
        data[0x800:0x804] = b"\xbb\xbc\xbd\xff"
        struct.pack_into("<I", data, module.ANIMATIONS + 4, GBA_BASE + 0x1000)
        struct.pack_into("<I", data, module.ANIMATIONS + 163 * 4, GBA_BASE + 0x1100)
        data[0x1000] = 8
        rom = RomImage(bytes(data))
        # An adapter would normally grant these original verified table regions.
        for at, size in ((module.STATS, 938 * 12), (module.NAMES, 938 * 13), (module.DESCRIPTIONS, 937 * 4)):
            rom.authorize(at, at + size, "synthetic original move table")
        with patch.object(module, "VERIFIED_SHA256", hashlib.sha256(data).hexdigest()):
            manager = MoveAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        return rom, manager

    def test_actual_new_id_relocates_all_tables_and_pp_references_atomically(self):
        rom, manager = self.manager()
        rom.write(module.STATS + 2 * 12 + 1, b"\x4b")
        rom.add_free_range(0x1F80000, 0x1F88000)
        before = rom.data
        self.assertEqual(manager.add_move(1, {"name": "新增冲击", "power": 80, "category": 1, "description": "发动攻击。"}), 938)
        self.assertTrue(manager.active)
        self.assertEqual(manager.layout["count"], 939)
        layout = manager.layout
        for table in ("stats", "names", "descriptions"):
            for at, delta in manager.references[table]:
                self.assertEqual(rom.pointer(at), layout[table] + delta)
        self.assertEqual(rom.read(layout["stats"] + 2 * 12 + 1, 1), b"\x4b")
        self.assertEqual(rom.read(module.STATS, 938 * 12), before[module.STATS:module.STATS + 938 * 12])
        self.assertEqual(decode_text(rom.read(layout["names"] + 938 * 13, 13)), "新增冲击")
        self.assertEqual(rom.read(layout["stats"] + 938 * 12 + 1, 1), b"\x50")
        self.assertEqual(struct.unpack("<I", rom.read(module.RANDOM_MAXIMUM, 4))[0], 938)
        self.assertEqual(rom.pointer(module.NEW_ANIMATION), 0x1000)
        self.assertEqual(manager.validate(), [])
        self.assertFalse(manager.can_add)
        rom.undo()
        self.assertEqual(rom.data, before)
        self.assertFalse(manager.active)
        self.assertEqual(manager.layout["count"], 938)
        rom.redo()
        self.assertEqual(manager.validate(), [])
        with self.assertRaises(RomError):
            manager.add_move(1, {"name": "第二招"})

    def test_missing_or_exhausted_approved_space_rolls_back_every_write(self):
        rom, manager = self.manager()
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.add_move(1, {"name": "新招式"})
        rom.add_free_range(0x1F80000, 0x1F83000)
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.add_move(1, {"name": "新招式"})
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.history, [])
        self.assertTrue(manager.can_add)

    def test_invalid_input_and_effect_extension_are_rejected_without_changes(self):
        rom, manager = self.manager()
        for template, fields in [(2, {"name": "测试"}), (True, {"name": "测试"}), (1, {}),
                                 (1, {"name": "测试", "effect": 1}), (1, {"name": "测试", "category": 2}),
                                 (1, {"name": "测试", "power": 0}), (1, {"name": "测试", "pp": 0}),
                                 (1, {"name": "测试", "priority": 128}), (1, {"name": "过长的技能招式名称"})]:
            with self.subTest(template=template, fields=fields), self.assertRaises(RomError):
                manager.add_move(template, fields)
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.history, [])

    def test_inconsistent_literals_and_new_effect_are_validation_errors(self):
        rom, manager = self.manager()
        rom.write(module.RANDOM_MAXIMUM, struct.pack("<I", 938))
        self.assertTrue(manager.validate())
        rom.undo()
        rom.add_free_range(0x1F80000, 0x1F88000)
        manager.add_move(1, {"name": "测试"})
        stats = manager.layout["stats"]
        rom.write(stats + 938 * 12, b"\x01")
        self.assertTrue(manager.validate())
        rom.undo()
        at = module.PP_REFERENCES[0]
        rom.write_pointer(at, module.STATS + 4)
        self.assertTrue(manager.validate())
        rom.undo()
        self.assertEqual(manager.validate(), [])

    def test_restored_native_literals_infer_layout_without_manifest_state(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F88000)
        manager.add_move(1, {"name": "测试"})
        with patch.object(module, "VERIFIED_SHA256", rom.sha256):
            restored = MoveAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        self.assertEqual(restored.layout, manager.layout)
        self.assertEqual(restored.validate(), [])

    def test_aqua_cutter_preserves_high_crit_and_adds_native_sharpness_membership(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F88000)
        manager.add_move(163, {"name": "水波刀", "description": "水刃攻击，容易击中要害。"})
        self.assertEqual(manager.template_id, 163)
        row = rom.read(manager.layout["stats"] + 938 * 12, 12)
        self.assertEqual((row[1], row[2], row[3], row[4], row[8], row[10]), (70, 11, 100, 20, 0x72, 0))
        self.assertEqual(rom.pointer(module.NEW_ANIMATION), 0x1100)
        slicing = rom.pointer(module.SLICING_REFERENCE)
        self.assertEqual(rom.read(slicing, 42), struct.pack("<21H", *module.SLICING_MOVES, 938, 65535))
        self.assertEqual(manager.validate(), [])
        manager.validate_fields({"effect": 0, "chance": 0, "target": 0, "flags": 0x72, "power": 99})
        for fields in ({"effect": 1}, {"flags": 0x73}, {"category": 2}, {"pp": 0}, {"power": 0}):
            with self.subTest(fields=fields), self.assertRaises(RomError):
                manager.validate_fields(fields)
        rom.write(slicing + 38, struct.pack("<H", 937))
        self.assertTrue(manager.validate())
        rom.undo()
        rom.undo()
        self.assertEqual(rom.data, rom.source)

    def test_unverified_source_does_not_grant_writes(self):
        rom = RomImage(bytes(192))
        with self.assertRaises(RomError):
            MoveAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        self.assertEqual(rom.regions, [])

    @unittest.skipUnless(verified_rom_path() is not None, "local original ROM unavailable")
    def test_real_rom_fingerprint_inventory_and_no_unapproved_allocation(self):
        rom = RomImage.from_file(verified_rom_path())
        manager = MoveAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        self.assertEqual(manager.layout, {"stats": module.STATS, "names": module.NAMES,
                                          "descriptions": module.DESCRIPTIONS, "count": 938})
        self.assertEqual(manager.validate(), [])
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.add_move(1, {"name": "测试冲击"})
        self.assertEqual(rom.data, rom.source)


if __name__ == "__main__":
    unittest.main()
