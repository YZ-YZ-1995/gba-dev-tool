from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from audit_next108_rom_map import literal_clues, scan_lz10
from gba_tool.resources import lz77_compress, lz77_stream_size


class GapEvidenceTests(unittest.TestCase):
    def test_lz10_requires_alignment_and_complete_stream_inside_gap(self):
        packed = lz77_compress(bytes(range(16)) * 16)
        size = lz77_stream_size(packed)
        data = bytes(4) + packed + bytes(5)
        rows = list(scan_lz10(data, [(1, len(data))]))
        self.assertEqual([(r["start"], r["end"], r["decodedBytes"], r["audit"]) for r in rows],
                         [(4, 4 + size, 256, "压缩流扫描")])
        self.assertFalse(list(scan_lz10(data, [(1, 4 + size - 1)])))
        self.assertFalse(list(scan_lz10(data[1:], [(0, len(data) - 1)])))
        damaged = bytearray(data)
        damaged[8] = 0x80  # First token cannot refer back to an empty output.
        self.assertFalse(list(scan_lz10(damaged, [(0, len(data))])))

    def test_literal_clues_respect_mirrors_and_exclusive_end(self):
        rom = struct.pack("<5I", 0x08000003, 0x0C000004, 0x0A000007, 0x08000008, 0x02000004)
        unknown = [{"start": 4, "end": 8, "kind": "unknown"}]
        literal_clues(rom, [{"start": 0, "end": len(rom), "label": "Thumb 字面量"}], unknown)
        self.assertEqual(unknown, [{"start": 4, "end": 8, "kind": "unknown",
                                    "literalClues": [[4, 0x0C000004], [8, 0x0A000007]]}])
