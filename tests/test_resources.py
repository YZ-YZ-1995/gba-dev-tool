import io
import struct
import unittest
import wave
import zlib

from gba_tool.resources import (
    ResourceError,
    decode_4bpp_tiles,
    decode_bgr555_palette,
    encode_4bpp_tiles,
    encode_bgr555_palette,
    lz77_compress,
    lz77_decompress,
    pcm8_to_wav,
    decode_indexed_bmp,
    encode_indexed_bmp,
    decode_indexed_png,
    encode_indexed_png,
    wav_to_pcm8,
)


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_fixture(width=4, height=1, bits=8, pixels=b"\0\0\1\2\3", colors=16,
                interlace=0, color_type=3, transparency=None, chunks=None):
    header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, color_type, 0, 0, interlace))
    palette = png_chunk(b"PLTE", bytes(component for i in range(colors) for component in (i, i, i)))
    alpha = png_chunk(b"tRNS", transparency) if transparency is not None else b""
    image_chunks = chunks if chunks is not None else png_chunk(b"IDAT", zlib.compress(pixels))
    return b"\x89PNG\r\n\x1a\n" + header + palette + alpha + image_chunks + png_chunk(b"IEND", b"")


class ResourceTests(unittest.TestCase):
    def test_lz77_known_literal_and_overlapping_reference(self):
        self.assertEqual(lz77_decompress(bytes.fromhex("10090000 10 414243 3002")), b"ABCABCABC")
        self.assertEqual(lz77_decompress(bytes.fromhex("10070000 40 41 3000")), b"A" * 7)
        self.assertEqual(lz77_decompress(bytes.fromhex("10030000 00 414243 0000")), b"ABC")

    def test_lz77_round_trip_and_alignment(self):
        for data in (b"", b"a", bytes(range(256)), b"ABCD" * 1024):
            with self.subTest(length=len(data)):
                encoded = lz77_compress(data)
                self.assertEqual(len(encoded) % 4, 0)
                self.assertEqual(lz77_decompress(encoded), data)
        self.assertEqual(lz77_compress(b"ABC"), bytes.fromhex("10030000 00 414243"))
        self.assertEqual(lz77_compress(b"A" * 7), bytes.fromhex("10070000 40 41 3000"))
        self.assertEqual(lz77_decompress(lz77_compress(bytes(range(256)) * 40)), bytes(range(256)) * 40)
        self.assertLess(len(lz77_compress(b"ABCD" * 1024)), 600)

    def test_bmp_indices_palette_and_malformed_inputs(self):
        pixels = [[(x + y) % 16 for x in range(16)] for y in range(8)]
        palette = [(value * 17,) * 3 for value in range(16)]
        encoded = encode_indexed_bmp(pixels, palette)
        self.assertEqual(decode_indexed_bmp(encoded), (pixels, palette))
        for data in (b"", encoded[:-1], b"XX" + encoded[2:]):
            with self.assertRaises(ResourceError):
                decode_indexed_bmp(data)

    def test_png_preserves_indices_duplicate_colors_odd_width_and_transparency(self):
        pixels = [[0, 2, 1], [3, 1, 0]]
        colors = [(4, 5, 6), (1, 2, 3), (4, 5, 6), (255, 0, 128)]
        encoded = encode_indexed_png(pixels, colors, transparent_index=0)
        self.assertEqual(decode_indexed_png(encoded), (pixels, colors))
        self.assertIn(png_chunk(b"tRNS", b"\0"), encoded)
        self.assertEqual(decode_indexed_png(encode_indexed_png(pixels, colors)), (pixels, colors))

    def test_png_reads_independent_8bit_filters_and_unused_trailing_palette(self):
        filtered = (b"\0\0\1\2\3" + b"\1\1\2\3\4" + b"\2\3\4\5\5"
                    + b"\3\0\2\2\2" + b"\4\xff\xfe\xff\1")
        expected = [[0, 1, 2, 3], [1, 3, 6, 10], [4, 7, 11, 15], [2, 6, 10, 14], [1, 4, 9, 15]]
        pixels, colors = decode_indexed_png(png_fixture(height=5, pixels=filtered, colors=256))
        self.assertEqual(pixels, expected)
        self.assertEqual(colors, [(i, i, i) for i in range(16)])

    def test_png_4bit_filters_apply_to_packed_bytes(self):
        data = png_fixture(height=3, bits=4, pixels=b"\0\x01\x23\1\x12\x22\2\x11\x11")
        self.assertEqual(decode_indexed_png(data)[0], [[0, 1, 2, 3], [1, 2, 3, 4], [2, 3, 4, 5]])
        self.assertEqual(decode_indexed_png(png_fixture(width=3, bits=4, pixels=b"\0\x12\x3f"))[0], [[1, 2, 3]])

    def test_png_consecutive_idat_and_ancillary_chunks(self):
        stream = zlib.compress(b"\0\0\1\2\3")
        chunks = (png_chunk(b"tEXt", b"Comment\0fixture") + png_chunk(b"IDAT", stream[:3])
                  + png_chunk(b"IDAT", b"") + png_chunk(b"IDAT", stream[3:])
                  + png_chunk(b"tEXt", b"Comment\0end"))
        self.assertEqual(decode_indexed_png(png_fixture(chunks=chunks))[0], [[0, 1, 2, 3]])

    def test_png_rejects_crc_truncation_signature_and_missing_chunks(self):
        encoded = png_fixture()
        corrupt = bytearray(encoded)
        corrupt[-1] ^= 1
        for data in (b"", b"XX" + encoded[2:], encoded[:-1], encoded[:-12], encoded + b"extra", bytes(corrupt),
                     encoded[:8] + png_chunk(b"PLTE", bytes(48)) + encoded[8:],
                     png_fixture(chunks=b""), encoded[:8] + struct.pack(">I4s", 0x7FFFFFFF, b"IHDR")):
            with self.subTest(data=data[:24]), self.assertRaises(ResourceError):
                decode_indexed_png(data)

    def test_png_rejects_nonindexed_interlaced_animation_and_bad_chunk_order(self):
        for data in (png_fixture(color_type=2), png_fixture(color_type=6), png_fixture(interlace=1),
                     png_fixture(bits=2), png_fixture(chunks=png_chunk(b"ABCD", b"")),
                     png_fixture(chunks=png_chunk(b"acTL", bytes(8))),
                     png_fixture(chunks=png_chunk(b"IDAT", b"") + png_chunk(b"tEXt", b"x\0y")
                                 + png_chunk(b"IDAT", zlib.compress(b"\0\0\1\2\3"))),
                     png_fixture(chunks=png_chunk(b"PLTE", bytes(48))),
                     png_fixture(chunks=png_chunk(b"tRNS", b"\0")),
                     png_fixture(chunks=png_chunk(b"abca", b""))):
            with self.subTest(data=data[:33]), self.assertRaises(ResourceError):
                decode_indexed_png(data)

    def test_png_rejects_dimensions_pixel_indices_palette_and_filters(self):
        for data in (png_fixture(width=0), png_fixture(width=0x7FFFFFFF), png_fixture(height=0),
                     png_fixture(colors=0), png_fixture(bits=4, colors=17),
                     png_fixture(colors=3), png_fixture(pixels=b"\0\0\1\2\x10", colors=256),
                     png_fixture(pixels=b"\5\0\1\2\3")):
            with self.subTest(data=data[:33]), self.assertRaises(ResourceError):
                decode_indexed_png(data)

    def test_png_rejects_decompression_bomb_truncated_or_extra_zlib_stream(self):
        for stream in (zlib.compress(bytes(1000000)), zlib.compress(b"\0\0\1\2\3")[:-1],
                       zlib.compress(b"\0\0\1\2\3") + zlib.compress(b"extra"),
                       zlib.compress(b"\0\0\1\2\3") + b"extra", b"not zlib"):
            with self.subTest(length=len(stream)), self.assertRaises(ResourceError):
                decode_indexed_png(png_fixture(chunks=png_chunk(b"IDAT", stream)))

    def test_png_rejects_unrepresentable_alpha(self):
        self.assertEqual(decode_indexed_png(png_fixture(transparency=b"\0\xff"))[0], [[0, 1, 2, 3]])
        for alpha in (b"", b"\x80", b"\xff\0", bytes(17)):
            with self.subTest(alpha=alpha), self.assertRaises(ResourceError):
                decode_indexed_png(png_fixture(transparency=alpha))

    def test_png_encoder_rejects_invalid_rows_colors_and_transparency(self):
        for pixels, colors, transparent in (([], [(0, 0, 0)], None), ([[0]], [], None),
                                           ([[0]], [(1, 2)], None), ([[1]], [(0, 0, 0)], None),
                                           ([[True]], [(0, 0, 0)], None),
                                           ([[0], [0, 0]], [(0, 0, 0)], None),
                                           ([[0]], [(0, 0, 0)], True),
                                           ([[0]], [(0, 0, 0)], 1)):
            with self.subTest(pixels=pixels), self.assertRaises(ResourceError):
                encode_indexed_png(pixels, colors, transparent)

    def test_lz77_rejects_malformed_or_excessive_output(self):
        for data in (b"", b"\x11\0\0\0", b"\x10\x01\0\0",
                     bytes.fromhex("10030000 80 0000"),
                     bytes.fromhex("10030000 80 00"),
                     bytes.fromhex("10030000 00 4142"),
                     bytes.fromhex("10030000 40 41 0000")):
            with self.subTest(data=data), self.assertRaises(ResourceError):
                lz77_decompress(data)
        with self.assertRaises(ResourceError):
            lz77_decompress(lz77_compress(b"1234"), max_output_size=3)
        with self.assertRaises(ResourceError):
            lz77_decompress(lz77_compress(b"1234"), max_output_size=-1)
        with self.assertRaises(ResourceError):
            lz77_compress("ABC")

    def test_tile_nibble_order_and_multitile_order(self):
        tile = bytes([0x21] + [0] * 31)
        self.assertEqual(decode_4bpp_tiles(tile, 8, 8)[0], [1, 2, 0, 0, 0, 0, 0, 0])
        pixels = [[(x // 8 + 2 * (y // 8)) for x in range(16)] for y in range(16)]
        expected = b"".join(bytes([index | index << 4]) * 32 for index in range(4))
        self.assertEqual(encode_4bpp_tiles(pixels), expected)
        self.assertEqual(decode_4bpp_tiles(expected, 16, 16), pixels)

    def test_tiles_reject_bad_dimensions_pixels_and_length(self):
        for width, height in ((0, 8), (7, 8), (8, -8), (True, 8)):
            with self.subTest(width=width, height=height), self.assertRaises(ResourceError):
                decode_4bpp_tiles(b"\0" * 32, width, height)
        with self.assertRaises(ResourceError):
            decode_4bpp_tiles(b"\0" * 31, 8, 8)
        for pixels in ([], [[0] * 8] * 7, [[16] * 8] * 8,
                       [[True] * 8] * 8, [[0] * 8] * 7 + [[0] * 7], [0] * 8):
            with self.subTest(pixels=pixels), self.assertRaises(ResourceError):
                encode_4bpp_tiles(pixels)

    def test_palette_primary_colors_and_all_channel_values(self):
        colors = [(0, 0, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
        expected = bytes.fromhex("0000 1f00 e003 007c ff7f")
        self.assertEqual(encode_bgr555_palette(colors), expected)
        self.assertEqual(decode_bgr555_palette(expected), colors)
        self.assertEqual(decode_bgr555_palette(b"\xff\xff"), [(255, 255, 255)])
        for shift in (0, 5, 10):
            data = b"".join((component << shift).to_bytes(2, "little") for component in range(32))
            self.assertEqual(encode_bgr555_palette(decode_bgr555_palette(data)), data)

    def test_palette_rejects_bad_colors(self):
        with self.assertRaises(ResourceError):
            decode_bgr555_palette(b"\0")
        for colors in (None, [(1, 2)], [(0, 0, 256)], [(0, -1, 0)], [(True, 0, 0)]):
            with self.subTest(colors=colors), self.assertRaises(ResourceError):
                encode_bgr555_palette(colors)

    def test_wav_signed_conversion_and_round_trip(self):
        pcm = bytes.fromhex("80 ff 00 01 7f")
        encoded = pcm8_to_wav(pcm, 13379)
        with wave.open(io.BytesIO(encoded), "rb") as reader:
            self.assertEqual(reader.getnchannels(), 1)
            self.assertEqual(reader.getsampwidth(), 1)
            self.assertEqual(reader.readframes(5), bytes.fromhex("00 7f 80 81 ff"))
        self.assertEqual(wav_to_pcm8(encoded), (pcm, 13379))
        self.assertEqual(wav_to_pcm8(pcm8_to_wav(b"", 8000)), (b"", 8000))

    def test_wav_rejects_truncation_unsupported_format_and_invalid_rates(self):
        for data in (b"", b"not a wave", pcm8_to_wav(b"123456", 8000)[:-1]):
            with self.subTest(data=data), self.assertRaises(ResourceError):
                wav_to_pcm8(data)
        for rate in (0, -1, True, 0x100000000):
            with self.subTest(rate=rate), self.assertRaises(ResourceError):
                pcm8_to_wav(b"", rate)
        for channels, width in ((2, 1), (1, 2)):
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as writer:
                writer.setnchannels(channels)
                writer.setsampwidth(width)
                writer.setframerate(8000)
                writer.writeframes(b"\0" * 8)
            with self.assertRaises(ResourceError):
                wav_to_pcm8(buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
