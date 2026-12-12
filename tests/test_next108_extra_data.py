from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_next108_extra_data import (
    extra_data_spans, frontier_spans, legacy_evolutions, legacy_species_spans, level_spans, palette_lookup, word_sound_spans,
)
from audit_next108_field_scripts import text_end
from gba_tool.adapters import encode_text


class MessageTests(unittest.TestCase):
    def test_control_arguments_and_long_dialogue(self):
        message = b"\xfc\x01\x04\xfd\x02" + encode_text("你好！" * 40)
        self.assertGreater(len(message), 128)
        self.assertEqual(text_end(message + b"\xff", 0), len(message))
        for bad in (b"\x00\xff", b"\xfd\xff", b"\xfc\x01\xff", b"\xfc\xff", message[:-1]):
            with self.subTest(length=len(bad)):
                self.assertIsNone(text_end(bad, 0))

    def test_wrong_release_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "指纹"):
            list(extra_data_spans(bytes(64)))


class ExtraDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = next((ROOT / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("未附 next108 标准版")
        cls.rom = path.read_bytes()

    def test_verified_banks_and_repeatable_editor_links(self):
        original = dict(table="level_up", id=25, label="皮卡丘升级招式数据", start=0x1D85BA0, end=0x1D85BDF)
        editor = {"references": [original]}
        rows = list(extra_data_spans(self.rom, editor))
        links = list(editor["references"])
        self.assertEqual(list(extra_data_spans(self.rom, editor)), rows)
        self.assertEqual(editor["references"], links)
        self.assertEqual(len(links), 1367)
        self.assertEqual({r["id"] for r in links}, set(range(1367)))
        self.assertIn(original, links)
        self.assertTrue(any(r["id"] == 2 and r["start"] == 0x1D85F8A and r["end"] == 0x1D85FBA for r in links))
        extents = {(r["start"], r["end"]) for r in rows}
        self.assertIn((0x5CED2E, 0x5D5ACA), extents)
        self.assertIn((0x5D5ACC, 0x5D97BC), extents)
        self.assertIn((0x5DCECC, 0x5DCEDC), extents)
        self.assertIn((0x24419A, 0x248D2F), extents)
        self.assertIn((0x1607ABF, 0x160D7CA), extents)
        self.assertIn((0x1110C00, 0x1119C60), extents)
        self.assertIn((0x1119C60, 0x111C5A0), extents)
        self.assertIn((0x5F5494, 0x5FA1D4), extents)
        self.assertIn((0x5FE468, 0x60A168), extents)

    def test_palette_lookup_needs_reader_boundary_and_rgb555_values(self):
        row = palette_lookup(self.rom)
        self.assertEqual((row["start"], row["end"]), (0x54014C, 0x54C14C))
        rom = bytearray(self.rom)
        for offset in (0xAB7EA, 0xACB78, 0x54C14B):
            with self.subTest(offset=hex(offset)):
                rom[offset] ^= 0x80
                with self.assertRaisesRegex(ValueError, "调色板转换"):
                    palette_lookup(rom)
                rom[offset] ^= 0x80

    def test_old_table_copy_and_six_slot_word_audio_require_exact_evidence(self):
        rom = bytearray(self.rom)
        rom[0x1119C5F] ^= 1
        with self.assertRaisesRegex(ValueError, "基础资料"):
            list(legacy_species_spans(rom))
        rom[0x5FE468] = 52
        with self.assertRaisesRegex(ValueError, "发音槽位"):
            list(word_sound_spans(rom))

    def test_old_evolutions_check_unchanged_rows_and_all_new_targets(self):
        row = legacy_evolutions(self.rom)
        self.assertEqual((row["start"], row["end"]), (0xFC2C80, 0xFCFAC0))
        for at in (0x6D140, 0xFC2C80 + 40, 0xFC2C80 + 26 * 40 + 4, 0x1FF1BF0 + 26 * 40 + 4):
            rom = bytearray(self.rom)
            rom[at] ^= 1
            with self.subTest(offset=hex(at)), self.assertRaisesRegex(ValueError, "进化"):
                legacy_evolutions(rom)

    def test_invalid_member_pointer_and_move_are_rejected(self):
        rom = bytearray(self.rom)
        rom[0x5D5ACC + 48] ^= 2
        with self.assertRaisesRegex(ValueError, "训练家记录"):
            list(frontier_spans(rom))
        rom[0x1D85F8A:0x1D85F8C] = b"\xff\xff"
        with self.assertRaisesRegex(ValueError, "升级招式或等级"):
            list(level_spans(rom, None))
