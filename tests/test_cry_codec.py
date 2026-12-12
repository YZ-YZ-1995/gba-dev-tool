import unittest

from gba_tool.cries import DELTA, bdpcm_size, decode_bdpcm
from gba_tool.cry_codec import encode_bdpcm
from gba_tool.resources import ResourceError


class CryEncoderTests(unittest.TestCase):
    def test_exact_pcm_values_and_every_partial_block_length(self):
        pcm = bytes([0, 1, 5, 14, 30, 46, 30, 14, 5, 1, 0, 255, 251, 247] * 10)
        for length in range(1, 140):
            with self.subTest(length=length):
                encoded = encode_bdpcm(pcm[:length])
                self.assertEqual(len(encoded), bdpcm_size(length))
                self.assertEqual(decode_bdpcm(encoded, length), pcm[:length])

    def test_extreme_deltas_never_wrap_into_opposite_sign(self):
        pcm = bytes([127, 128, 127, 128] * 17)
        decoded = decode_bdpcm(encode_bdpcm(pcm), len(pcm))
        signed = [value if value < 128 else value - 256 for value in decoded]
        original = [value if value < 128 else value - 256 for value in pcm]
        for i in range(1, len(pcm)):
            if i % 64:
                candidates = [signed[i - 1] + d for d in DELTA if -128 <= signed[i - 1] + d <= 127]
                self.assertEqual(abs(signed[i] - original[i]), min(abs(value - original[i]) for value in candidates))
        self.assertEqual(decoded[0], pcm[0])
        self.assertEqual(decoded[64], pcm[64])

    def test_rejects_empty_or_non_binary_pcm(self):
        for pcm in (b"", None, "not bytes"):
            with self.subTest(pcm=pcm), self.assertRaises(ResourceError):
                encode_bdpcm(pcm)
