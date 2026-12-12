from itertools import pairwise
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_tileset_anims import tile_animation_spans
from gba_tool.web_rom_map import load_rom_map


class TilesetAnimationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / load_rom_map().report["rom"]["file"]
        if not path.is_file():
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()

    def test_frame_lengths_shared_pointers_and_owners(self):
        rows = list(tile_animation_spans(self.rom))
        self.assertTrue(all(a["end"] <= b["start"] for a, b in pairwise(rows)))
        records = {row["start"]: row for row in rows}
        self.assertEqual(records[0x510368]["end"], 0x510388)
        self.assertEqual(records[0x510764]["end"], 0x510774)
        self.assertEqual(records[0x510644]["decodedBytes"], 128)
        self.assertIn("0x00510764[0]", records[0x510644]["note"])
        self.assertIn("0x00510764[2]", records[0x510644]["note"])
        self.assertEqual(records[0x5182A4]["end"], 0x518EA4)
        self.assertIn({"group": 0, "id": 7, "name": "琉璃市"}, records[0x9EA610]["maps"])
        self.assertNotIn("maps", records[0x9EA290])
        self.assertEqual(records[0xD85640]["codec"], "BGR555")
        # An overlapping PCM sample, an odd pointer and gaps without a
        # validated transfer must not be interpreted as animation frames.
        for offset in (0x6CDFFC, 0xA1659, 0x514A04, 0x515B6C, 0x51E2A4):
            self.assertFalse(any(r["start"] <= offset < r["end"] for r in rows))

    def test_rejects_bad_dispatch_count_target_palette_and_overlapping_frame(self):
        changed = bytearray(self.rom)
        for at in (0x9EA210, 0x9EA24F, 0x515344, 0x52487C, 0x51036B):
            with self.subTest(offset=hex(at)):
                changed[at] ^= 1
                with self.assertRaises(ValueError):
                    list(tile_animation_spans(changed))
                changed[at] ^= 1
        struct.pack_into("<I", changed, 0x510764, 0x08510648)
        with self.assertRaisesRegex(ValueError, "边界重叠"):
            list(tile_animation_spans(changed))
