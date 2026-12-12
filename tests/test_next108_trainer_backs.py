from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_trainer_backs import trainer_back_spans


class TrainerBackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = next((ROOT / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()
        cls.rows = sorted(trainer_back_spans(cls.rom), key=lambda row: row["start"])

    def test_frame_directories_and_palette_boundaries(self):
        self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(self.rows, self.rows[1:])))
        frames = [row for row in self.rows if row.get("codec") == "4bpp"]
        self.assertEqual([row["start"] for row in frames],
                         [*range(0xD66480, 0xD77480, 2048), *range(0x159A000, 0x15A2000, 2048)])
        for row in frames:
            self.assertEqual((row["end"] - row["start"], row["width"], row["height"]), (2048, 64, 64))
        palettes = [row for row in self.rows if row.get("codec") == "LZ10"]
        self.assertEqual(len(palettes), 12)
        self.assertTrue(all(row["decodedBytes"] == 32 for row in palettes))
        cropped = next(row for row in palettes if row["start"] == 0x3021E0)
        self.assertEqual(cropped["end"], 0x302209)
        self.assertIn("多出 16 B", cropped["note"])

    def test_reject_corrupt_readers_frames_and_animation(self):
        damaged = bytearray(self.rom)
        for at in (0x6A168, 0x1D79CE4, 0x2FF42C, 0x1D79C64, 0x305C38, 0xD77480, 0x302207):
            with self.subTest(at=at):
                damaged[at] ^= 1
                with self.assertRaises(ValueError):
                    list(trainer_back_spans(damaged))
                damaged[at] ^= 1
