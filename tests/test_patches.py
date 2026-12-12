"""Format vectors are constructed independently of the production encoder."""

import random
import unittest
from struct import pack
from zlib import crc32

from gba_tool.patches import PatchError, apply_bps, apply_ips, create_bps, create_ips, read_bps_metadata


def bps_vector(source, target, body, sizes=None):
    """Small (<128 byte) BPS vector with hand-encoded sizes/actions."""
    source_size, target_size = sizes or (len(source), len(target))
    data = b"BPS1" + bytes((source_size | 0x80, target_size | 0x80, 0x80)) + body
    data += pack("<II", crc32(source), crc32(target))
    return data + pack("<I", crc32(data))


class IpsTests(unittest.TestCase):
    def test_literal_and_rle_vector(self):
        patch = bytes.fromhex("5041544348 000001 0002 4142 000005 0000 0003 5A 454F46")
        self.assertEqual(apply_ips(b"abcdefghij", patch), b"aABdeZZZij")

    def test_truncate_vector(self):
        self.assertEqual(apply_ips(b"abcdef", b"PATCHEOF\x00\x00\x03"), b"abc")
        self.assertEqual(apply_ips(b"a", b"PATCHEOF\x00\x00\x03"), b"a")

    def test_create_vector(self):
        self.assertEqual(create_ips(b"abc", b"aXc"), b"PATCH\0\0\1\0\1XEOF")
        self.assertEqual(create_ips(b"abc", b"a"), b"PATCHEOF\0\0\1")

    def test_growth_zero_fill_and_long_record(self):
        for source, target in ((b"a", b"a\0\0"), (b"", b"X" * 70000)):
            with self.subTest(length=len(target)):
                self.assertEqual(apply_ips(source, create_ips(source, target)), target)

    def test_eof_offset(self):
        source = b"\0" * (0x454F46 + 2)
        target = source[:0x454F46] + b"X\0"
        patch = create_ips(source, target)
        self.assertEqual(patch[5:8], bytes.fromhex("454F45"))
        self.assertEqual(apply_ips(source, patch), target)

    def test_32mib_base_can_preserve_unchanged_tail(self):
        source = b"\0" * (32 * 1024 * 1024)
        target = b"X" + source[1:]
        self.assertEqual(apply_ips(source, create_ips(source, target)), target)
        with self.assertRaisesRegex(PatchError, "BPS"):
            create_ips(source, source[:-1] + b"X")
        with self.assertRaisesRegex(PatchError, "BPS"):
            create_ips(source, source[:-1])

    def test_reject_malformed(self):
        invalid = (b"", b"BPS1", b"PATCH", b"PATCHEO", b"PATCHEOFx",
                   b"PATCHEOF1234", b"PATCH\0\0\0\0", b"PATCH\0\0\0\0\2A",
                   b"PATCH\0\0\0\0\0\0\0XEOF", b"PATCH\0\0\0\0\0\0\1",
                   b"PATCH\xff\xff\xff\0\2ABEOF")
        for patch in invalid:
            with self.subTest(patch=patch), self.assertRaises(PatchError):
                apply_ips(b"abc", patch)


class BpsTests(unittest.TestCase):
    def test_metadata_roundtrip_and_bound(self):
        metadata = b'{"format":"allocation-fixture"}'
        patch = create_bps(b"abc", b"aXc", metadata)
        self.assertEqual(read_bps_metadata(patch), metadata)
        self.assertEqual(apply_bps(b"abc", patch), b"aXc")
        with self.assertRaises(PatchError):
            create_bps(b"", b"", b"A" * (1024 * 1024 + 1))
        with self.assertRaises(PatchError):
            read_bps_metadata(patch[:-1] + bytes([patch[-1] ^ 1]))

    def test_known_empty_vector(self):
        # Independent published empty BPS1 vector, including the patch CRC32.
        vector = bytes.fromhex("42505331 808080 00000000 00000000 931FD85E")
        self.assertEqual(create_bps(b"", b""), vector)
        self.assertEqual(apply_bps(b"", vector), b"")

    def test_all_actions_vector(self):
        source = b"abcdef"
        # SourceRead(2), SourceCopy(2,+4), TargetRead(2,XY), TargetCopy(4,+4).
        patch = bps_vector(source, b"abefXYXYXY", bytes.fromhex("84 86 88 855859 8F88"))
        self.assertEqual(apply_bps(source, patch), b"abefXYXYXY")

    def test_negative_relative_offsets_vector(self):
        # SourceCopy(2,+2), SourceCopy(2,-4), TargetCopy(2,+0), TargetCopy(2,-2).
        patch = bps_vector(b"abcdef", b"cdabcdcd", bytes.fromhex("8684 8689 8780 8785"))
        self.assertEqual(apply_bps(b"abcdef", patch), b"cdabcdcd")

    def test_metadata_vector(self):
        patch = bytearray(bps_vector(b"a", b"a", b"\x80"))
        patch[6:7] = b"\x83xml"
        patch[-4:] = pack("<I", crc32(patch[:-4]))
        self.assertEqual(apply_bps(b"a", bytes(patch)), b"a")

    def test_large_variable_integers(self):
        source = bytes(range(256)) * 1000
        target = source[:17000] + b"A" * 9000 + source[26000:] + b"tail"
        self.assertEqual(apply_bps(source, create_bps(source, target)), target)

    def test_wrong_source_and_crc_corruption(self):
        patch = create_bps(b"abc", b"aXc")
        with self.assertRaisesRegex(PatchError, "source CRC32"):
            apply_bps(b"def", patch)
        for offset in (4, len(patch) - 12, len(patch) - 8, len(patch) - 1):
            corrupt = bytearray(patch)
            corrupt[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(PatchError, "patch CRC32"):
                apply_bps(b"abc", bytes(corrupt))
        wrong_target_crc = bytearray(patch)
        wrong_target_crc[-8] ^= 1
        wrong_target_crc[-4:] = pack("<I", crc32(wrong_target_crc[:-4]))
        with self.assertRaisesRegex(PatchError, "target CRC32"):
            apply_bps(b"abc", bytes(wrong_target_crc))

    def test_reject_invalid_actions(self):
        invalid = (
            bps_vector(b"a", b"", b"\x80"),  # Output exceeds declared size.
            bps_vector(b"a", b"x", b"\x83\x80"),  # Copy from unwritten target.
            bps_vector(b"a", b"x", b"\x82\x83"),  # Negative source offset.
            bps_vector(b"a", b"x", b"\x82\x84"),  # Source offset too large.
            bps_vector(b"", b"x", b"\x80"),  # SourceRead out of bounds.
            bps_vector(b"a", b"x", b"\x81"),  # Missing literal.
            bps_vector(b"a", b"x", b""),  # Missing output.
            bps_vector(b"a", b"x", b"\x00" * 11),  # Unbounded integer.
            bps_vector(b"a", b"x", b"\x00"),  # Unterminated integer.
            bps_vector(b"a", b"x", b"\x83\x83"),  # Negative target offset.
            bps_vector(b"a", b"x", b"\x82"),  # Missing relative offset.
            bps_vector(b"a", b"x", b"\x80", sizes=(2, 1)),  # Source size.
        )
        for patch in invalid:
            with self.subTest(patch=patch), self.assertRaises(PatchError):
                apply_bps(b"a", patch)

    def test_all_truncations_rejected(self):
        patch = create_bps(b"abc", b"aXc")
        for length in range(len(patch)):
            with self.subTest(length=length), self.assertRaises(PatchError):
                apply_bps(b"abc", patch[:length])


class RoundtripTests(unittest.TestCase):
    def test_deterministic_randomized_roundtrips(self):
        rng = random.Random(42)
        pairs = [(b"", b""), (b"abc", b""), (b"", b"abc"), (b"abc", b"abc")]
        for _ in range(30):
            source = rng.randbytes(rng.randrange(0, 300))
            target = bytearray(source[:rng.randrange(0, len(source) + 1)])
            target.extend(rng.randbytes(rng.randrange(0, 100)))
            for _ in range(min(5, len(target))):
                target[rng.randrange(len(target))] = rng.randrange(256)
            pairs.append((source, bytes(target)))
        for create, apply in ((create_ips, apply_ips), (create_bps, apply_bps)):
            for source, target in pairs:
                with self.subTest(format=create.__name__, lengths=(len(source), len(target))):
                    self.assertEqual(apply(source, create(source, target)), target)

    def test_input_types_and_limits(self):
        for create in (create_ips, create_bps):
            with self.subTest(function=create.__name__), self.assertRaises(PatchError):
                create("not bytes", b"")
        for apply in (apply_ips, apply_bps):
            with self.subTest(function=apply.__name__), self.assertRaises(PatchError):
                apply(b"", "not bytes")


if __name__ == "__main__":
    unittest.main()
