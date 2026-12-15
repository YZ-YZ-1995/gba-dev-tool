from itertools import pairwise
from pathlib import Path
import random
import unittest

from gba_tool import character_art as art
from gba_tool.resources import lz77_decompress


class CharacterCodecTests(unittest.TestCase):
    def test_compression_limit_and_round_trip(self):
        for raw in (bytes(range(32)), b"\x00\xFF" * 1024, random.Random(123).randbytes(2048)):
            stream = art._compress(raw, 2308, "测试")
            self.assertEqual(lz77_decompress(stream), raw)
            with self.assertRaisesRegex(ValueError, "原空间"):
                art._compress(raw, len(stream) - 1, "测试")

    def test_palette_preserves_unused_bit_and_locks_transparency(self):
        original = b"\x00\x80" * 16
        colors = ["#000000"] * 16
        colors[7] = "#fc0000"
        self.assertEqual(art._palette(colors, original), original[:14] + b"\x1f\x80" + original[16:])
        colors[0] = "#ffffff"
        with self.assertRaisesRegex(ValueError, "透明色"):
            art._palette(colors, original)

    def test_unverified_reference_rejected(self):
        with self.assertRaisesRegex(ValueError, "next108"):
            art.regions(bytes(4096))


class TrainerPortraitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        path = next((root / "artifacts" / "ue56-next108-development").glob("*.gba"), None)
        if path is None:
            path = next((root / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()
        cls.rows = art.catalog(cls.rom)

    def test_index_and_shared_stream_protection(self):
        self.assertEqual(len({row["key"] for row in self.rows}), 300)
        self.assertEqual(sum(row["editable"] for row in self.rows), 296)
        self.assertEqual(sum(row["group"] == "背面" for row in self.rows), 50)
        regions = art.regions(self.rom)
        self.assertTrue(all(a[1] <= b[0] for a, b in pairwise(regions)))
        self.assertTrue(all(not start <= ptr < end for start, end in regions for ptr in art._SHARED))
        self.assertTrue(any(row["aliases"] for row in self.rows))
        for row in self.rows:
            info = art.detail(self.rom, row["key"])
            self.assertEqual(len(info["pixels"]), 4096)
            self.assertEqual(len(info["palette"]), 16)
            if info["editable"]:
                self.assertEqual(art.edits(self.rom, row["key"], info), [])
            else:
                with self.assertRaisesRegex(ValueError, "重叠"):
                    art.edits(self.rom, row["key"], info)

    def test_front_71_retired_owner_is_read_only(self):
        info = art.detail(self.rom, "front:71")
        self.assertFalse(info["editable"])
        self.assertIn("空间回收", info["notice"])
        self.assertFalse(any(a < 0x36EF80 and b > 0x367BA0 for a, b in art.regions(self.rom)))
        info["pixels"][2080] ^= 1
        with self.assertRaisesRegex(ValueError, "重叠"):
            art.edits(self.rom, info["key"], info)

    def test_back_palette_shared_across_frames_pixels_independent(self):
        key = "back:0:0"
        data = art.detail(self.rom, key)
        other = art.detail(self.rom, "back:0:1")
        data["pixels"][1088] ^= 10
        data["palette"][7] = "#ff0000" if data["palette"][7] != "#ff0000" else "#00ff00"
        changes = art.edits(self.rom, key, data)
        self.assertEqual([at for at, _ in changes], [data["offset"], 0x305B60])
        rom = bytearray(self.rom)
        for at, raw in changes:
            rom[at:at + len(raw)] = raw
        result = art.detail(rom, key, reference=self.rom)
        self.assertEqual(result["pixels"], data["pixels"])
        preview = art.detail(rom, "back:0:1", reference=self.rom)
        self.assertEqual(preview["pixels"], other["pixels"])
        self.assertEqual(preview["palette"], data["palette"])
        front = art.detail(rom, "front:71", reference=self.rom)
        self.assertEqual(front["palette"], data["palette"])
        self.assertIn("背面 00", front["notice"])
        self.assertIn("正面 071", preview["notice"])

    def test_overlapping_palette_denied_even_with_an_editable_image(self):
        info = art.detail(self.rom, "front:104")
        self.assertTrue(info["editable"])
        self.assertFalse(info["paletteEditable"])
        info["palette"][9] = "#ffffff" if info["palette"][9] != "#ffffff" else "#000000"
        with self.assertRaisesRegex(ValueError, "重叠"):
            art.edits(self.rom, "front:104", info)

    def test_front_edits_keep_original_capacity_and_reject_overflow(self):
        key = next(row["key"] for row in self.rows if row["group"] == "正面" and row["editable"])
        data = art.detail(self.rom, key)
        rom = bytearray(self.rom)
        for pixels in ([0] * 4096, [i % 16 for i in range(4096)]):
            (at, encoded), = art.edits(rom, key, {"pixels": pixels}, reference=self.rom)
            self.assertLessEqual(len(encoded), data["capacity"])
            rom[at:at + len(encoded)] = encoded
            result = art.detail(rom, key, reference=self.rom)
            self.assertEqual(result["capacity"], data["capacity"])
            self.assertEqual(result["pixels"], pixels)
        with self.assertRaisesRegex(ValueError, "原空间"):
            art.edits(rom, key, {"pixels": random.Random(912).choices(range(16), k=4096)}, reference=self.rom)

    def test_reject_stale_pointers_and_bad_input(self):
        key = "back:0:0"
        rom = bytearray(self.rom)
        for address in (0x5DF78, 0x101BE90, 0x1D79CE4, art._ptr(rom, 0x1D79B44 + 12)):
            rom[address] ^= 1
            with self.assertRaisesRegex(ValueError, "指针"):
                art.detail(rom, key, reference=self.rom)
            rom[address] ^= 1
        for pixels in ([], [True] * 4096, [16] * 4096, [-1] * 4096, [1.5] * 4096):
            with self.assertRaises(ValueError):
                art.edits(self.rom, key, {"pixels": pixels})
        for palette in (None, ["#000000"] * 15, ["#zz0000"] * 16):
            with self.assertRaises(ValueError):
                art.edits(self.rom, key, {"pixels": [0] * 4096, "palette": palette})
        with self.assertRaises(ValueError):
            art.edits(self.rom, "back:-1:0", {})
