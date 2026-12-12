from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_fonts import font_spans


class FontTests(unittest.TestCase):
    def test_invalid_hook_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "中文编码"):
            list(font_spans(bytes(64)))

    def test_font_addresses_and_reserved_slots(self):
        path = next((ROOT / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            self.skipTest("需要 next108 标准版 ROM")
        rom = path.read_bytes()
        rows = sorted(font_spans(rom), key=lambda r: r["start"])
        self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(rows, rows[1:])))
        pages = {r["start"]: r for r in rows if "glyphs" in r}
        self.assertEqual(len(pages), 56)
        self.assertEqual(sum(len(r["glyphs"]) for r in pages.values()), 2 * 6762)
        for base in (0xE3CF64, 0xEAAF64):
            for index, code, first in ((0, 0x0100, "啊"), (5, 0x0700, "疆"), (25, 0x1C00, "耒")):
                row = pages[base + index * 0x4000]
                self.assertEqual((row["firstCode"], row["glyphs"][0]), (code, first))
                self.assertEqual(row["end"] - row["start"], len(row["glyphs"]) * 64)
        for addr in (0xEA4D21, 0xF186C4, 0xE48E00):
            self.assertFalse(any(row["start"] <= addr < row["end"] for row in rows))
        self.assertTrue(any(r["start"] == 0x6542E4 and r["end"] == 0x6544E4 for r in rows))
        variants = [r for r in rows if r.get("confidence") == "layout"]
        self.assertEqual([r["start"] for r in variants], [0x65C4E4, 0x6644E4, 0x6646E4, 0x66C6E4])
        self.assertEqual(variants[-1]["end"], 0x66C8E4)
        damaged = bytearray(rom)
        damaged[0x65C4E4] = 1
        with self.assertRaisesRegex(ValueError, "字库变体"):
            list(font_spans(damaged))
        damaged[0x65C4E4] = rom[0x65C4E4]
        damaged[0xE3CF64] = 0
        with self.assertRaisesRegex(ValueError, "中文字形"):
            list(font_spans(damaged))
