import unittest

from scripts.emulator_smoke import rgb_frame


class PixelTests(unittest.TestCase):
    def test_rgb565_ignores_row_padding(self):
        raw = bytes.fromhex("00f8e007ffff1f000000ffff")
        self.assertEqual(rgb_frame(raw, 2, 2, 6, 2),
                         bytes((255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0)))

    def test_xrgb8888_and_1555_channel_order(self):
        self.assertEqual(rgb_frame(bytes.fromhex("12345600"), 1, 1, 4, 1),
                         bytes.fromhex("563412"))
        self.assertEqual(rgb_frame(bytes.fromhex("ff7f"), 1, 1, 2, 0), b"\xff\xff\xff")
