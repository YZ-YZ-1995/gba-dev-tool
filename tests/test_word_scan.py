import struct
import unittest

from gba_tool.word_scan import reuse_word_scans, rom_range_words, word_sites


class WordScanTests(unittest.TestCase):
    def test_index_keeps_overlapping_unaligned_words_and_is_snapshot_scoped(self):
        word = 0x08080808
        data = bytes.fromhex("0808080808") + b"\xff" * 0x400000 + struct.pack("<I", word)
        expected = [0, 1, len(data) - 4]
        self.assertEqual(list(word_sites(data, word)), expected)

        with reuse_word_scans():
            self.assertEqual(list(word_sites(data, word)), expected)
            edited = b"\xff\xff" + data[2:]
            self.assertEqual(list(word_sites(edited, word)), [len(edited) - 4])
            self.assertEqual(list(word_sites(data, word)), expected)

    def test_mirrored_range_crosses_upper_halfword_boundary(self):
        words = (0x09000000, 0x0AFFFFFF, 0x0D000001, 0x0B000000, 0x08FFFFFE, 0x0EFFFFFF)
        data = b"_" + b"___".join(struct.pack("<I", value) for value in words)
        data += b"\xff" * 0x400000
        expected = [(1, words[0]), (8, words[1]), (22, words[3])]

        self.assertEqual(list(rom_range_words(data, 0xFFFFFF, 0x1000001)), expected)
        with reuse_word_scans():
            self.assertEqual(list(rom_range_words(data, 0xFFFFFF, 0x1000001)), expected)
