import unittest

from gba_tool.rom import Change, RomImage, RomError
from gba_tool.validation import reuse_rom_proofs, rom_proof


class RomTests(unittest.TestCase):
    def setUp(self):
        self.rom = RomImage(bytes([255]) * 512)
        self.rom.authorize(192, 208, "verified fixture table")

    def test_rom_proof_reuses_only_unchanged_input_within_one_pass(self):
        snapshots = []

        @rom_proof
        def check(rom):
            snapshots.append(rom.read(192, 1))
            return {"contents": [snapshots[-1]], "regions": len(rom.regions)}

        with reuse_rom_proofs(self.rom):
            check(self.rom)["contents"].clear()
            self.assertEqual(check(self.rom), {"contents": [b"\xff"], "regions": 1})
            self.assertEqual(snapshots, [b"\xff"])
            self.rom.authorize(208, 212, "new fixture table")
            self.assertEqual(check(self.rom)["regions"], 2)
            self.rom.write(192, b"A")
            self.assertEqual(check(self.rom)["contents"], [b"A"])
        check(self.rom)
        self.assertEqual(snapshots, [b"\xff", b"\xff", b"A", b"A"])

    def test_bounds_and_permissions(self):
        for start, size in ((-1, 1), (512, 1), (0, -1), (False, 1)):
            with self.assertRaises(RomError):
                self.rom.read(start, size)
        with self.assertRaises(RomError):
            self.rom.write(191, b"abc")
        with self.assertRaises(TypeError):
            self.rom.data[192] = 1
        self.assertEqual(self.rom.source, bytes([255]) * 512)

    def test_atomic_nested_undo_redo(self):
        with self.rom.transaction("all fields"):
            self.rom.write(192, b"A")
            with self.rom.transaction("second field"):
                self.rom.write(193, b"B")
        self.assertEqual(len(self.rom.history), 1)
        self.assertEqual(self.rom.read(192, 2), b"AB")
        self.rom.undo()
        self.assertEqual(self.rom.read(192, 2), b"\xff\xff")
        self.rom.redo()
        self.assertEqual(self.rom.read(192, 2), b"AB")
        with self.assertRaises(RomError):
            with self.rom.transaction("rollback"):
                self.rom.write(192, b"C")
                self.rom.write(0, b"NO")
        self.assertEqual(self.rom.read(192, 2), b"AB")
        self.assertEqual(len(self.rom.history), 1)

    def test_nested_savepoint(self):
        with self.rom.transaction("outer"):
            self.rom.write(192, b"A")
            try:
                with self.rom.transaction("inner"):
                    self.rom.write(192, b"B")
                    raise RuntimeError("fail")
            except RuntimeError:
                pass
            self.rom.write(193, b"C")
        self.assertEqual(self.rom.read(192, 2), b"AC")

    def test_failed_nested_transaction_restores_only_its_permissions(self):
        with self.rom.transaction("outer"):
            self.rom.authorize(208, 212, "outer region")
            self.rom.add_free_range(224, 232)
            outer_regions, outer_free = self.rom.regions.copy(), self.rom.free_ranges.copy()
            with self.assertRaises(RuntimeError):
                with self.rom.transaction("inner"):
                    self.rom.authorize(212, 216, "inner region")
                    self.rom.add_free_range(240, 248)
                    self.rom.write(212, b"X")
                    raise RuntimeError("fail")
            self.assertEqual(self.rom.regions, outer_regions)
            self.assertEqual(self.rom.free_ranges, outer_free)
            self.assertEqual(self.rom.read(212, 1), b"\xff")
            self.rom.write(208, b"A")
        self.assertEqual(self.rom.regions, outer_regions)
        self.assertEqual(self.rom.free_ranges, outer_free)

    def test_failed_outer_transaction_restores_permissions(self):
        regions, free_ranges = self.rom.regions.copy(), self.rom.free_ranges.copy()
        with self.assertRaises(RuntimeError):
            with self.rom.transaction("outer"):
                self.rom.authorize(208, 212, "temporary region")
                self.rom.add_free_range(224, 232)
                self.rom.write(208, b"X")
                raise RuntimeError("fail")
        self.assertEqual(self.rom.regions, regions)
        self.assertEqual(self.rom.free_ranges, free_ranges)
        self.assertEqual(self.rom.read(208, 1), b"\xff")

    def test_allocator_requires_approved_space_and_undo(self):
        with self.assertRaises(RomError):
            self.rom.allocate(4)
        self.rom.add_free_range(256, 288)
        with self.rom.transaction("resource"):
            first = self.rom.allocate(5)
            second = self.rom.allocate(5, 8)
            self.assertEqual((first, second), (256, 264))
            self.rom.write(first, b"12345")
            self.rom.write_pointer(192, first)
        self.assertEqual(self.rom.pointer(192), first)
        self.rom.undo()
        self.assertEqual(self.rom.allocations, [])
        self.assertEqual(self.rom.read(first, 5), b"\xff" * 5)
        self.rom.redo()
        self.assertEqual(self.rom.pointer(192), first)
        self.assertFalse([i for i in self.rom.validate() if i["severity"] == "error"])

    def test_allocation_write_permission_keeps_exact_boundaries(self):
        self.rom.add_free_range(256, 288)
        self.assertEqual(self.rom.allocate(8), 256)
        self.assertTrue(self.rom._writable(256, 264))
        self.assertTrue(self.rom._writable(258, 260))
        self.assertFalse(self.rom._writable(255, 264))
        self.assertFalse(self.rom._writable(256, 265))
        self.assertFalse(self.rom._writable(256, 264, allocations=[]))
        self.rom.recycle(192, 200)
        self.assertFalse(self.rom._writable(192, 200, allocations=[]))

    def test_free_conflicts_and_exhaustion(self):
        with self.assertRaises(RomError):
            self.rom.add_free_range(200, 220)
        self.rom.add_free_range(256, 264)
        self.assertEqual(self.rom.allocate(8), 256)
        with self.assertRaises(RomError):
            self.rom.allocate(1)
        with self.assertRaises(RomError):
            self.rom.authorize(260, 268, "conflict")

    def test_owned_write_shortcut_preserves_retired_holes_and_adjacent_regions(self):
        self.rom.authorize(208, 224, "adjacent verified region")
        self.rom.recycle(196, 200)
        self.assertTrue(self.rom._writable(192, 196))
        self.assertFalse(self.rom._writable(192, 200))
        self.assertFalse(self.rom._writable(196, 200))
        self.assertTrue(self.rom._writable(196, 200, recycled=[]))
        self.assertTrue(self.rom._writable(200, 224))
        self.assertFalse(self.rom._writable(200, 225))
        self.assertEqual(self.rom._active_regions([(220, 224), (196, 200)]),
                         [(192, 196, "verified fixture table"),
                          (200, 208, "verified fixture table"),
                          (208, 220, "adjacent verified region")])

    def test_invalid_pointer_and_new_edit_clears_redo(self):
        with self.assertRaises(RomError):
            self.rom.pointer(192)
        self.rom.write(192, b"a")
        self.rom.undo()
        self.rom.write(193, b"b")
        with self.assertRaises(RomError):
            self.rom.redo()

    def test_recycle_owned_data_allocate_and_undo(self):
        self.rom.write(192, b"original payload")
        original = self.rom.data
        with self.rom.transaction("retire and replace"):
            self.rom.recycle(192, 208)
            self.assertEqual(self.rom.read(192, 16), b"\xff" * 16)
            self.assertFalse(self.rom._writable(192, 208))
            at = self.rom.allocate(8)
            self.assertEqual(at, 192)
            self.rom.write(at, b"new data")
            with self.assertRaises(RomError):
                self.rom.write(200, b"unallocated")
        self.assertEqual(self.rom.recycled_ranges, [(192, 208)])
        self.assertFalse([i for i in self.rom.validate() if i["severity"] == "error"])
        self.rom.undo()
        self.assertEqual(self.rom.data, original)
        self.assertEqual(self.rom.recycled_ranges, [])
        self.assertEqual(self.rom.allocations, [])
        self.rom.redo()
        self.assertEqual(self.rom.read(192, 8), b"new data")
        self.assertEqual(self.rom.recycled_ranges, [(192, 208)])
        self.assertEqual(self.rom.allocations, [(192, 200)])

    def test_recycle_only_verified_unallocated_ranges(self):
        self.rom.add_free_range(256, 272)
        for a, b in ((208, 216), (200, 216), (256, 272), (192, 192)):
            with self.assertRaises(RomError):
                self.rom.recycle(a, b)
        self.rom.recycle(192, 200)
        with self.assertRaises(RomError):
            self.rom.recycle(196, 204)
        self.rom.recycle(200, 208)
        self.assertEqual(self.rom.recycled_ranges, [(192, 208)])
        self.assertEqual(self.rom.allocate(16), 256)
        self.assertEqual(self.rom.allocate(4), 192)
        with self.assertRaises(RomError):
            self.rom.recycle(192, 196)

    def test_recycle_rollback_and_nested_savepoint(self):
        self.rom.write(192, b"0123456789ABCDEF")
        original = self.rom.data
        with self.assertRaises(RomError):
            with self.rom.transaction("failed replacement"):
                self.rom.recycle(192, 208)
                self.rom.allocate(8)
                self.rom.write(204, b"fail")
        self.assertEqual(self.rom.data, original)
        self.assertEqual(self.rom.recycled_ranges, [])
        self.assertEqual(self.rom.allocations, [])
        with self.rom.transaction("outer"):
            self.rom.recycle(192, 200)
            try:
                with self.rom.transaction("inner"):
                    self.rom.recycle(200, 208)
                    self.rom.allocate(8)
                    raise RuntimeError("fail")
            except RuntimeError:
                pass
            self.assertEqual(self.rom.recycled_ranges, [(192, 200)])
            self.assertEqual(self.rom.allocations, [])
            self.assertEqual(self.rom.read(200, 8), b"89ABCDEF")
        self.assertEqual([event[1:] for event in self.rom.history[-1].allocation_events],
                         [("recycle", 192, 200)])

    def test_replay_clear_allows_only_owned_ff_and_journal_audit(self):
        self.rom.write(192, b"original payload")
        self.rom.recycled_ranges = [(192, 208)]
        self.rom.write(192, b"\xff" * 16)
        with self.assertRaises(RomError):
            self.rom.write(192, b"unallocated")
        with self.assertRaises(RomError):
            self.rom.write(208, b"\xff")
        self.assertFalse([i for i in self.rom.validate() if i["severity"] == "error"])
        self.rom.history[-1].changes.append(Change(192, b"\xff", b"bad"))
        self.assertTrue([i for i in self.rom.validate() if "Unauthorized journal" in i["message"]])

    def test_recycled_pool_integrity_and_allocation_content_check(self):
        self.rom.recycled_ranges = [(208, 224)]
        self.assertTrue([i for i in self.rom.validate() if "Recycled space" in i["message"]])
        self.rom.recycled_ranges = []
        self.rom.recycle(192, 208)
        self.rom._data[192] = 0
        self.assertTrue([i for i in self.rom.validate() if "Unallocated recycled" in i["message"]])
        with self.assertRaises(RomError):
            self.rom.allocate(4)

    def test_fixed_allocation_uses_approved_or_recycled_pool_and_undo(self):
        self.rom.add_free_range(256, 288)
        with self.rom.transaction("fixed payloads"):
            self.assertEqual(self.rom.allocate(8, 8, at=272), 272)
            self.assertEqual(self.rom.allocate(8), 256)
            self.rom.recycle(192, 208)
            self.assertEqual(self.rom.allocate(4, at=196), 196)
            self.rom.write(196, b"data")
        allocations = [(272, 280), (256, 264), (196, 200)]
        self.assertEqual(self.rom.allocations, allocations)
        self.rom.undo()
        self.assertEqual(self.rom.allocations, [])
        self.assertEqual(self.rom.recycled_ranges, [])
        self.rom.redo()
        self.assertEqual(self.rom.allocations, allocations)
        self.assertEqual(self.rom.read(196, 4), b"data")

    def test_fixed_allocation_rejects_unapproved_misaligned_occupied_and_changed(self):
        for at in (0, 192, 256, True, 509):
            with self.subTest(at=at), self.assertRaises(RomError):
                self.rom.allocate(4, at=at)
        self.rom.add_free_range(256, 288)
        with self.assertRaisesRegex(RomError, "aligned"):
            self.rom.allocate(4, 8, at=260)
        self.rom.allocate(8, at=264)
        with self.assertRaisesRegex(RomError, "overlaps"):
            self.rom.allocate(4, at=268)
        self.rom._data[280] = 0
        with self.assertRaisesRegex(RomError, "contents changed"):
            self.rom.allocate(4, at=280)
        self.assertEqual(self.rom.allocations, [(264, 272)])


if __name__ == "__main__":
    unittest.main()
