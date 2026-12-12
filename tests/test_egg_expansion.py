import hashlib
import struct
import unittest
from unittest.mock import patch

import gba_tool.egg_expansion as egg
from gba_tool.rom import RomImage, RomError


def payload(records=310, tail_moves=1):
    words = []
    for species in range(1, records + 1):
        words.extend([20000 + species] + [33] * 9)
    words.extend([21200] + [938] * tail_moves + [65535])
    return struct.pack(f"<{len(words)}H", *words)


class EggExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = bytearray(b"\xff" * 0x2000000)
        for at, raw in egg.NATIVE_EVIDENCE:
            data[at:at + len(raw) // 2] = bytes.fromhex(raw)
        for at, raw in egg.SPLIT_HOOKS:
            data[at:at + len(raw)] = raw
        for at in egg.POINTERS:
            struct.pack_into("<I", data, at, 0x08000000 + egg.SOURCE_OFFSET)
        struct.pack_into("<I", data, 0x1D00210, 1201)
        struct.pack_into("<I", data, 0x1D53DAC, 938)
        struct.pack_into("<5H", data, egg.SOURCE_OFFSET, 20001, 33, 20004, 52, 65535)
        cls.source = bytes(data)
        cls.fingerprint = hashlib.sha256(cls.source).hexdigest()

    def setUp(self):
        finger = patch.object(egg, "SOURCE_SHA256", self.fingerprint)
        finger.start()
        self.addCleanup(finger.stop)
        self.rom = RomImage(self.source)
        self.manager = egg.EggExpansion(self.rom)

    def approve_fixture_arena(self):
        # An explicit range in synthetic test data, never ROM free-space proof.
        self.rom.add_free_range(0x1F80000, 0x1F88000)

    def test_relocation_preserves_both_native_readers_and_inclusive_bound(self):
        self.approve_fixture_arena()
        raw = payload()
        self.assertGreater(len(raw) // 2, egg.SOURCE_WORDS)
        at, count = self.manager.relocate(raw)
        self.assertNotEqual(at, egg.SOURCE_OFFSET)
        self.assertEqual(count, 3897)
        self.assertEqual(self.manager.capacity, 3896)
        self.assertEqual(self.rom.read(at, len(raw)), raw)
        self.assertEqual(self.rom.read(at + len(raw), count * 2 - len(raw)), b"\xff" * (count * 2 - len(raw)))
        for ref in egg.POINTERS:
            self.assertEqual(self.rom.pointer(ref), at)
        self.assertEqual(self.rom.read(egg.BOUND_OFFSET, 4), struct.pack("<I", 3896))
        self.assertEqual(self.manager.validate(), [])
        self.assertEqual(self.rom.read(egg.SOURCE_OFFSET, egg.SOURCE_WORDS * 2), self.source[egg.SOURCE_OFFSET:egg.SOURCE_OFFSET + egg.SOURCE_WORDS * 2])

    def test_missing_species_search_can_read_every_native_index_inside_the_allocation(self):
        self.approve_fixture_arena()
        at, count = self.manager.relocate(payload())
        allocation = self.rom.read(at, count * 2)
        reads = [struct.unpack_from("<H", allocation, index * 2)[0] for index in range(3897)]
        self.assertEqual(reads[-1], 65535)
        self.assertNotIn(21199, reads)

    def test_exact_payload_limit_and_next_word_rejected(self):
        self.approve_fixture_arena()
        raw = payload(records=389, tail_moves=4)
        self.assertEqual(len(raw) // 2, 3896)
        at, _ = self.manager.relocate(raw)
        self.assertEqual(self.rom.read(at + 3896 * 2, 2), b"\xff\xff")
        before = self.rom.data
        with self.assertRaisesRegex(RomError, "native search capacity"):
            self.manager.relocate(payload(records=389, tail_moves=5))
        self.assertEqual(self.rom.data, before)

    def test_second_growth_uses_existing_allocation_and_undo_recovers_each_layout(self):
        self.approve_fixture_arena()
        first = self.manager.relocate(payload())
        first_data = self.rom.data
        self.assertEqual(self.manager.relocate(payload(records=320)), first)
        self.assertEqual(len(self.rom.allocations), 1)
        self.rom.undo()
        self.assertEqual(self.rom.data, first_data)
        self.assertTrue(self.manager.active)
        self.rom.undo()
        self.assertFalse(self.manager.active)
        self.assertEqual(self.manager.word_count, egg.SOURCE_WORDS)
        self.assertEqual(self.manager.capacity, egg.SOURCE_WORDS)
        self.assertEqual(self.rom.data, self.source)
        self.rom.redo()
        self.assertTrue(self.manager.active)
        self.assertEqual(self.manager.validate(), [])

    def test_no_approved_space_and_malformed_payloads_leave_original_untouched(self):
        with self.assertRaisesRegex(RomError, "approved free space"):
            self.manager.relocate(payload())
        for raw in (b"\xff", b"\x01\0", struct.pack("<3H", 1, 33, 65535),
                    struct.pack("<4H", 20001, 20001, 33, 65535),
                    struct.pack("<4H", 20001, 33, 65535, 52)):
            with self.assertRaises(RomError):
                self.manager.relocate(raw)
        self.assertEqual(self.rom.data, self.source)
        self.assertEqual(self.rom.allocations, [])
        self.assertEqual(self.rom.history, [])

    def test_native_reference_tampering_is_detected(self):
        self.approve_fixture_arena()
        self.manager.relocate(payload())
        self.rom.write_pointer(egg.POINTERS[1], egg.SOURCE_OFFSET)
        self.assertIn("pointers disagree", self.manager.validate()[0]["message"])
        self.rom.undo()
        self.assertEqual(self.manager.validate(), [])

    def test_native_capacity_counts_allow_species_1201_and_move_939_without_raising_search_bound(self):
        self.approve_fixture_arena()
        self.rom.authorize(0x1D00210, 0x1D00214, "synthetic species capacity literal")
        self.rom.authorize(0x1D53DAC, 0x1D53DB0, "synthetic move capacity literal")
        self.rom.write(0x1D00210, struct.pack("<I", 1202))
        self.rom.write(0x1D53DAC, struct.pack("<I", 939))
        raw = struct.pack("<4H", 21201, 939, 33, 65535)
        at, count = self.manager.relocate(raw)
        self.assertEqual(self.rom.read(at, len(raw)), raw)
        self.assertEqual(count, 3897)
        self.assertEqual(self.manager.validate(), [])
        before = self.rom.data
        for values in ((21202, 939, 65535), (21201, 940, 65535)):
            with self.assertRaisesRegex(RomError, "invalid marker or move ID"):
                self.manager.relocate(struct.pack("<3H", *values))
            self.assertEqual(self.rom.data, before)


if __name__ == "__main__":
    unittest.main()
