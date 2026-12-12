from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_next108_messages import extended_end, menu_spans, message_table_spans, quiz_spans


class MessageFormatTests(unittest.TestCase):
    def test_control_arguments_must_fit_and_terminator_stays_in_bank(self):
        text = bytes.fromhex("fc 13 58 f8 00 fd 02 fc 09 ff")
        self.assertEqual(extended_end(text, 0, len(text)), len(text))
        self.assertIsNone(extended_end(text, 0, len(text) - 1))
        for raw in ("fc 13 ff", "fc 04 00 00 ff", "fc 22 ff", "fd ff", "f8 30 ff", "00 ff"):
            with self.subTest(raw=raw):
                self.assertIsNone(extended_end(bytes.fromhex(raw), 0, 50))

    def test_release_fingerprint_is_required(self):
        with self.assertRaisesRegex(ValueError, "指纹"):
            list(message_table_spans(bytes(256)))


class MessageBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = next((ROOT / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("未附 next108 标准版")
        cls.rom = path.read_bytes()

    def test_independent_evidence_does_not_overlap_known_ranges(self):
        occupied = [{"start": 0x1DCA01, "end": 0x1DCA14}]
        rows = list(message_table_spans(self.rom, occupied))
        extents = {(row["start"], row["end"]) for row in rows}
        self.assertNotIn((0x1DCA01, 0x1DCA14), extents)
        self.assertIn((0x5E821B, 0x5E841F), extents)
        self.assertIn((0x5E91FC, 0x5E9210), extents)
        self.assertIn((0x1847B34, 0x18486AA), extents)
        self.assertIn((0x18486BE, 0x184A4C5), extents)
        self.assertIn((0x189911B, 0x1899643), extents)
        self.assertEqual(sum(row["label"] == "英文图鉴描述文本" for row in rows), 264)
        self.assertIn((0xAC124C, 0xAC12AB), extents)
        self.assertFalse(any(start <= 0xAC12B8 < end for start, end in extents))

    def test_corrupt_pointer_anchors_and_quiz_index_are_rejected(self):
        altered = bytearray(self.rom)
        altered[0x90A4] ^= 1
        with self.assertRaisesRegex(ValueError, "指针"):
            list(menu_spans(altered))
        altered[0x1847664] ^= 1
        with self.assertRaisesRegex(ValueError, "题库"):
            list(quiz_spans(altered))
