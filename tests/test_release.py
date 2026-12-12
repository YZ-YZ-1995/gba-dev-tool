"""Releasing a superseded allocation must hand the space back, never leak it."""

import unittest

from gba_tool.rom import RomError, RomImage

SIZE = 0x8000
FREE = (0x1000, 0x1800, 0xFF)
ZERO_FREE = (0x3000, 0x3800, 0x00)
OWNED = (0x2000, 0x2800, "preserved engine data")


def image():
    data = bytearray([0x11]) * SIZE
    for start, end, fill in (FREE, ZERO_FREE):
        data[start:end] = bytes([fill]) * (end - start)
    rom = RomImage(bytes(data))
    rom.add_free_range(FREE[0], FREE[1], FREE[2])
    rom.add_free_range(ZERO_FREE[0], ZERO_FREE[1], ZERO_FREE[2])
    rom.authorize(OWNED[0], OWNED[1], OWNED[2])
    return rom


class ReleaseFromApprovedFreeSpaceTests(unittest.TestCase):
    def test_space_returns_to_the_arena_with_its_fill_byte(self):
        rom = image()
        at = rom.allocate(0x40, at=FREE[0])
        rom.write(at, b"\x5a" * 0x40)
        rom.release(at, at + 0x40)
        self.assertEqual(rom.read(at, 0x40), b"\xff" * 0x40)
        self.assertEqual(rom.allocations, [])
        # A free-range release must not be double counted as retired space.
        self.assertEqual(rom.recycled_ranges, [])
        self.assertEqual(rom.free_ranges, [FREE, ZERO_FREE])
        self.assertEqual([i for i in rom.validate() if i["severity"] == "error"], [])

    def test_zero_fill_arena_is_cleared_to_zero_not_ff(self):
        rom = image()
        at = rom.allocate(0x20, at=ZERO_FREE[0])
        rom.write(at, b"\x5a" * 0x20)
        rom.release(at, at + 0x20)
        self.assertEqual(rom.read(at, 0x20), b"\x00" * 0x20)
        self.assertEqual(rom.recycled_ranges, [])

    def test_released_space_can_be_allocated_again(self):
        rom = image()
        first = rom.allocate(0x100, at=FREE[0])
        rom.write(first, b"\x5a" * 0x100)
        rom.release(first, first + 0x100)
        again = rom.allocate(0x100, at=FREE[0])
        self.assertEqual(again, first)
        self.assertEqual(rom.allocations, [(first, first + 0x100)])


class ReleaseFromRecycledSpaceTests(unittest.TestCase):
    def test_recycled_allocation_returns_to_the_same_pool(self):
        rom = image()
        rom.recycle(OWNED[0], OWNED[0] + 0x100)
        at = rom.allocate(0x30, at=OWNED[0])
        rom.write(at, b"\x5a" * 0x30)
        rom.release(at, at + 0x30)
        self.assertEqual(rom.read(at, 0x30), b"\xff" * 0x30)
        self.assertEqual(rom.allocations, [])
        # Already retired space must not be registered a second time.
        self.assertEqual(rom.recycled_ranges, [(OWNED[0], OWNED[0] + 0x100)])
        again = rom.allocate(0x30, at=OWNED[0])
        self.assertEqual(again, at)


class ReleaseFromPreservedDataTests(unittest.TestCase):
    """An allocation that no pool reflects must fall back to retired space.

    This is the defensive branch: releasing a table that lives in preserved
    engine data rather than in an approved arena. The state is seeded directly
    because a normal allocation is always made out of a pool.
    """

    def seeded(self, spans):
        rom = image()
        for start, end in spans:
            rom.allocations.append((start, end))
            rom.write(start, b"\x5a" * (end - start))
        return rom

    def test_preserved_data_becomes_recycled_space(self):
        rom = self.seeded([(OWNED[0], OWNED[0] + 0x30)])
        at = OWNED[0]
        rom.release(at, at + 0x30)
        self.assertEqual(rom.read(at, 0x30), b"\xff" * 0x30)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.recycled_ranges, [(at, at + 0x30)])
        self.assertEqual([i for i in rom.validate() if i["severity"] == "error"], [])

    def test_adjacent_releases_merge_into_one_pool(self):
        rom = self.seeded([(OWNED[0], OWNED[0] + 0x20), (OWNED[0] + 0x20, OWNED[0] + 0x40)])
        rom.release(OWNED[0], OWNED[0] + 0x20)
        rom.release(OWNED[0] + 0x20, OWNED[0] + 0x40)
        self.assertEqual(rom.recycled_ranges, [(OWNED[0], OWNED[0] + 0x40)])


class ReleaseRefusalTests(unittest.TestCase):
    def test_unregistered_span_is_refused(self):
        rom = image()
        with self.assertRaisesRegex(RomError, "whole registered allocation"):
            rom.release(FREE[0], FREE[0] + 0x10)

    def test_partial_span_is_refused(self):
        rom = image()
        at = rom.allocate(0x40, at=FREE[0])
        with self.assertRaisesRegex(RomError, "whole registered allocation"):
            rom.release(at, at + 0x20)
        self.assertEqual(len(rom.allocations), 1)


class ReleaseUndoTests(unittest.TestCase):
    def test_undo_restores_the_superseded_table(self):
        rom = image()
        at = rom.allocate(0x40, at=FREE[0])
        rom.write(at, b"\x5a" * 0x40)
        rom.release(at, at + 0x40)
        self.assertEqual(rom.allocations, [])
        rom.undo()
        self.assertEqual(rom.read(at, 0x40), b"\x5a" * 0x40)
        self.assertEqual(rom.allocations, [(at, at + 0x40)])
        rom.redo()
        self.assertEqual(rom.read(at, 0x40), b"\xff" * 0x40)
        self.assertEqual(rom.allocations, [])

    def test_undo_restores_the_recycled_pool(self):
        rom = image()
        rom.allocations.append((OWNED[0], OWNED[0] + 0x30))
        rom.release(OWNED[0], OWNED[0] + 0x30)
        self.assertEqual(rom.recycled_ranges, [(OWNED[0], OWNED[0] + 0x30)])
        rom.undo()
        self.assertEqual(rom.recycled_ranges, [])
        self.assertEqual(rom.allocations, [(OWNED[0], OWNED[0] + 0x30)])


if __name__ == "__main__":
    unittest.main()
