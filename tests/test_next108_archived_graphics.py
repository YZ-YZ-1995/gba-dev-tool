from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from audit_next108_archived_graphics import archived_graphic_spans, sprite_prefixes, unpack_image
from gba_tool.resources import lz77_compress, lz77_stream_size


class ArchivedGraphicsTests(unittest.TestCase):
    def test_overlong_match_never_reads_past_the_verified_interval(self):
        packed = bytes.fromhex("10 20 00 00 60 12 f0 00 f0 00")
        self.assertEqual(unpack_image(packed, 0, len(packed)), (b"\x12" * 32, 10, 5))
        self.assertIsNone(unpack_image(packed, 0, len(packed) - 1))
        self.assertIsNone(unpack_image(packed[:4] + b"\x80" + packed[5:], 0, len(packed)))

    def test_palette_requires_a_neighbor_and_does_not_imply_ownership(self):
        data = lz77_compress(struct.pack("<16H", *range(16)))
        self.assertFalse(list(archived_graphic_spans(data, [], [], {}, {})))
        rows = list(archived_graphic_spans(data * 2, [], [], {}, {}))
        self.assertEqual([r["start"] for r in rows], [0, len(data)])
        self.assertTrue(all(r["confidence"] == "layout" and "owners" not in r for r in rows))
        self.assertFalse(list(archived_graphic_spans(data * 2, [(0, len(data))], [], {}, {})))

    def test_matching_prefix_excludes_the_next_resource(self):
        packed = lz77_compress(bytes(range(64)) * 32)
        length = lz77_stream_size(packed)
        stop = length - 1
        ref = len(packed)
        images = [dict(start=ref, end=ref + length, codec="LZ10", decodedBytes=2048,
                       owners=[dict(table="species", kind="back_sprite", id=1, pointerOffset=0)])]
        rom = packed * 2
        def extract(data, neighbors):
            return list(sprite_prefixes(data, [(0, stop)], images, {"1": "示例"}, neighbors))

        self.assertFalse(extract(rom, {}))
        self.assertFalse(extract(rom[:6] + b"\xff" + rom[7:], {stop: "调色板"}))
        row, = extract(rom, {stop: "调色板"})
        self.assertEqual((row["start"], row["end"]), (0, stop))
        self.assertNotIn("codec", row)
        self.assertNotIn("owners", row)
