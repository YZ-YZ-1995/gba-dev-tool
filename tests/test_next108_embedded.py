from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_embedded import embedded_spans
from gba_tool.web_rom_map import load_rom_map


class EmbeddedImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / load_rom_map().report["rom"]["file"]
        if not path.is_file():
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()

    def test_verified_stream_and_disjoint_map_records(self):
        rows = {r["start"]: r for r in embedded_spans(self.rom)}
        image = rows[0x9AA524]
        self.assertEqual((image["end"], image["codec"], image["decodedBytes"]), (0x9C0918, "LZ10", 133684))
        self.assertIn("Colosseum", image["label"])
        self.assertEqual(rows[0x9C095C]["end"], 0x9C0A8C)
        self.assertEqual(rows[0x9C0B18]["end"], 0x9C0B20)
        self.assertFalse(any(r["start"] < 0x9AA524 and r["end"] > 0x9AA424 for r in rows.values()))

    def test_rejects_inconsistent_loader_image_and_copy_bounds(self):
        for address in (0x16CE88, 0x9AA3D8, 0x9AA545, 0x9C0AF4, 0x9C0B10):
            with self.subTest(address=hex(address)):
                changed = bytearray(self.rom)
                changed[address] ^= 1
                with self.assertRaises(ValueError):
                    list(embedded_spans(changed))
