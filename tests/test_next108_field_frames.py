from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_field_frames import field_frame_spans


class FieldFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = next((ROOT / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()
        cls.rows = sorted(field_frame_spans(cls.rom), key=lambda row: row["start"])

    def test_doors_and_effects_use_exact_native_extents(self):
        rows = {row["start"]: row for row in self.rows}
        self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(self.rows, self.rows[1:])))
        for start, end, label in (
            (0x48F0CC, 0x48F3CC, "地图门开合动画图块"),
            (0x4955AC, 0x495BAC, "地图门开合动画图块"),
            (0x497174, 0x4973FC, "地图门音效查询目录"),
            (0x9F633C, 0x9F65F4, "地图门图形查询目录"),
            (0x9D9034, 0x9D9334, "地图门开合动画图块"),
            (0x5059F8, 0x505A8C, "地图特效精灵模板指针表"),
            (0x4F6EB8, 0x4F6F38, "地图特效图像帧"),
            (0x4FACB8, 0x4FACD8, "地图特效调色板"),
        ):
            self.assertEqual((rows[start]["end"], rows[start]["label"]), (end, label))
        self.assertEqual(rows[0x4955AC]["width"], 32)
        self.assertIn("0x393", rows[0x494E6C]["note"])
        self.assertIn("0x3D4", rows[0x494E6C]["note"])
        self.assertIn("0x0050CFD4", rows[0x4F7EB8]["note"])
        self.assertIn("0x0050D014", rows[0x4F7EB8]["note"])
        for offset in (0x48EFEC, 0x48F3CC, 0x4DD838):
            self.assertFalse(any(row["start"] <= offset < row["end"] for row in self.rows))

    def test_weather_sheets_match_native_size_and_tile_order(self):
        images = [r for r in self.rows if r["label"].startswith("天气图块 · ")]
        self.assertEqual([r["start"] for r in images], [
            0x54C2D0, 0x54CAD0, 0x54D2D0, 0x54DAD0, 0x54DAF0, 0x54DB10, 0x54DB50, 0x54EB50, 0x54F150,
        ])
        self.assertEqual(images[-1]["end"], 0x54FB50)
        self.assertEqual([r["label"].split(" · ")[1] for r in images],
                         ["斜雾", "水平雾", "云", "雪花 1", "雪花 2", "气泡", "火山灰", "雨滴", "沙暴"])
        for image in images:
            self.assertEqual(image["width"] * image["height"] // 2, image["end"] - image["start"])
        rows = {r["start"]: r for r in self.rows}
        for start in (0x54C270, 0x54C290, 0x54C2B0):
            self.assertEqual((rows[start]["end"], rows[start]["codec"]), (start + 32, "BGR555"))
        self.assertIn("0x0054FC64", rows[0x54DAD0]["note"])
        self.assertIn("0x0054FC6C", rows[0x54DAF0]["note"])

    def test_reject_corrupt_directory_and_frame_lengths(self):
        damaged = bytearray(self.rom)
        for offset in (0x8A950, 0x9F633C, 0x50CABC, 0x50D580, 0xAC41C, 0x54C290, 0x54F150,
                       0x54FC98, 0x54FC68, 0x54FD70, 0x54FD3E):
            with self.subTest(offset=offset):
                damaged[offset] ^= 0x40
                with self.assertRaises(ValueError):
                    list(field_frame_spans(damaged))
                damaged[offset] ^= 0x40
