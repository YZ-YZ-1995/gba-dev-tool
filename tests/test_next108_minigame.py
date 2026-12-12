from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_next108_minigame import (
    _rle, chat_spans, decoration_spans, fly_spans, mail_spans, marking_spans,
    minigame_spans, painting_spans, story_spans, contest_opponent_spans, screen_spans,
)


class PictureFrameTests(unittest.TestCase):
    def test_rle_stops_at_last_packet(self):
        stream = b"\x30\x06\0\0\x01AB\x81C"
        self.assertEqual(_rle(stream + b"\0\0\0", 0, 6), (len(stream), b"ABCCCC"))
        for bad in (stream[:3], stream[:6], stream[:-2], stream[:-1], stream[:-2] + b"\x82C"):
            with self.subTest(stream=bad), self.assertRaisesRegex(ValueError, "RLE"):
                _rle(bad, 0, 6)

    def test_wrong_release_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "指纹"):
            list(minigame_spans(bytes(64)))


class MinigameMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = next((ROOT / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("未附 next108 标准版")
        cls.rom = path.read_bytes()
        cls.rows = list(minigame_spans(cls.rom))

    def test_verified_extents_exclude_old_strings_and_alignment(self):
        extents = sorted((r["start"], r["end"]) for r in self.rows)
        self.assertTrue(all(end <= start for (_, end), (start, _) in zip(extents, extents[1:])))
        for interval in ((0x5880A4, 0x5898A4), (0x5898A4, 0x589904), (0x32C6C0, 0x32C8BE),
                         (0x32FFC0, 0x3307C0), (0x332F60, 0x3357A0), (0x3369A0, 0x3379A0),
                         (0x597E9C, 0x598030), (0x59D004, 0x59D0B4), (0x59E46C, 0x59E5D4),
                         (0x59E67C, 0x59EE7C), (0x59F048, 0x59F28C), (0x59F2B8, 0x59F3A8),
                         (0x5A1E3C, 0x5A1ED2), (0x5A1F94, 0x5A4514), (0x5A4748, 0x5A5BFC),
                         (0x5A9A9C, 0x5AAB1F), (0x5B02B0, 0x5B07BF), (0x5B07F4, 0x5B0830)):
            self.assertIn(interval, extents)
        for gap in (0x5980AA, 0x5980AB, 0x5A1E3A, 0x5AAB1F, 0x5B07BF):
            self.assertFalse(any(start <= gap < end for start, end in extents))
        self.assertEqual([a for a, b in extents if 0x9C1000 <= a < 0x9C1100], list(range(0x9C1090, 0x9C10F0, 16)))

    def test_lookup_counts_and_decoded_frames(self):
        labels = [r["label"] for r in self.rows]
        for prefix, count in (("快捷聊天词组 · ", 22), ("快捷聊天排序索引 · ", 45),
                              ("秘密基地装饰品 ", 121), ("信纸图块 · ", 12), ("信纸图块排列 · ", 12)):
            self.assertEqual(sum(label.startswith(prefix) for label in labels), count)
        sizes = sorted(r["decodedBytes"] for r in self.rows if r.get("codec") == "RLE")
        self.assertEqual(sizes, [2048] * 6 + [86 * 32] + [176 * 32] * 5)

    def test_corrupt_records_fail_independently_of_release_hash(self):
        for read, at, value in (
                (contest_opponent_spans, 0xDAC40, 0), (contest_opponent_spans, 0x5880A4 + 31, 0xFF),
                (screen_spans, 0x7BA88, 0xFF), (screen_spans, 0x32C6C1, 0x80),
                (chat_spans, 0x5980F8, 2), (chat_spans, 0x59D0B4, 0xFE),
                (marking_spans, 0x59EF26, 7), (story_spans, 0x59F049, 0),
                (fly_spans, 0x5A1E3E, 0), (mail_spans, 0x121768, 0),
                (decoration_spans, 0x5A5C1A, 10), (decoration_spans, 0x5A5C24, 0),
                (painting_spans, 0x5A1F94, 64), (painting_spans, 0x13060C, 0)):
            with self.subTest(at=hex(at)):
                changed = bytearray(self.rom)
                changed[at] = value
                with self.assertRaises(ValueError):
                    list(read(bytes(changed)))
