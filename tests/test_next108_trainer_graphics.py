from itertools import pairwise
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_trainers import trainer_graphics_spans
from gba_tool.web_rom_map import load_rom_map


class TrainerGraphicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / load_rom_map().report["rom"]["file"]
        if not path.is_file():
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()

    def test_verified_sizes_reused_tags_and_complete_last_tokens(self):
        rows = sorted(trainer_graphics_spans(self.rom), key=lambda r: r["start"])
        self.assertTrue(all(a["end"] <= b["start"] for a, b in pairwise(rows)))
        records = {row["start"]: row for row in rows}
        images = [records[0x101BE90 + 8 * i] for i in range(250)]
        colors = [records[0x101C660 + 8 * i] for i in range(250)]
        self.assertEqual(sum("标称 4,096" in row["note"] for row in images), 16)
        self.assertEqual(sum("裁剪" in row["note"] for row in images), 215)
        self.assertEqual(sum("裁剪" in row["note"] for row in colors), 90)
        self.assertIn("超出 6 B", records[0x12E9C28]["note"])
        self.assertEqual(records[0x12E9C28]["end"], 0x12EA15A)
        self.assertEqual(records[0x1597118]["decodedBytes"], 2048)
        self.assertEqual(records[0x12EA160]["decodedBytes"], 32)
        self.assertEqual(records[0x3051F8]["end"], 0x30536C)
        self.assertEqual(records[0x101CE30]["end"], 0x101D218)
        self.assertEqual(records[0x101D218]["end"], 0x101D600)
        self.assertEqual(sum("交叠" in row["note"] for row in images + colors), 6)
        self.assertIn("超出 16 B", colors[104]["note"])
        self.assertNotIn(0x1307170, records)
        self.assertNotIn(0x132E31C, records)

    def test_mismatched_literals_tags_lengths_and_animation_are_rejected(self):
        changed = bytearray(self.rom)
        for offset in (0x619DC, 0x5DF78, 0x101BE95, 0x101C664, 0x12E9C28, 0x101CE30, 0x101D218, 0x3051F8, 0x2FF53C):
            with self.subTest(offset=hex(offset)):
                changed[offset] ^= 1
                with self.assertRaises(ValueError):
                    list(trainer_graphics_spans(changed))
                changed[offset] ^= 1
