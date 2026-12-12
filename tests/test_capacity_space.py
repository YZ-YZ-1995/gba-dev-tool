import unittest
from types import SimpleNamespace
from unittest.mock import patch

from gba_tool.capacity import _grow_relocated
from gba_tool.rom import RomError, RomImage


class CapacitySpaceTests(unittest.TestCase):
    def fixture(self):
        rom = RomImage(b"\xff" * 0x4000)
        rom.authorize(0xC0, 0xC4, "fixture table pointer")
        rom.add_free_range(0x1000, 0x3000)
        old = rom.allocate(0x1000)
        payload = bytes(range(256)) * 16
        rom.write(old, payload)
        rom.write_pointer(0xC0, old)
        return rom, old, payload

    def grow(self, rom, refs, old, stride, count, rows, label):
        """Run the relocation against a synthetic ROM.

        _grow_relocated now takes a project and allocates through
        OwnedTableCompaction, which only accepts the verified UE55 image. These
        cases check the release-then-allocate space reuse, so the allocator is
        replaced by the plain arena allocator the synthetic ROM provides.
        """
        project = SimpleNamespace(rom=rom)
        with patch("gba_tool.table_compaction.OwnedTableCompaction") as compaction:
            compaction.return_value.allocate.side_effect = lambda size, **_: rom.allocate(size)
            return _grow_relocated(project, refs, old, stride, count, rows, label)

    def test_growth_reuses_old_space_when_a_second_full_copy_does_not_fit(self):
        rom, old, payload = self.fixture()
        with rom.transaction("Grow table"):
            new = self.grow(rom, [(0xC0, 0)], old, 4, 1024, [b"new!"], "fixture")
        self.assertEqual(new, old)
        self.assertEqual(rom.read(new, 0x1004), payload + b"new!")
        self.assertEqual(rom.pointer(0xC0), new)
        self.assertEqual(rom.allocations, [(new, new + 0x1004)])
        self.assertEqual([issue for issue in rom.validate() if issue["severity"] == "error"], [])
        rom.undo()
        self.assertEqual(rom.read(old, 0x1000), payload)
        self.assertEqual(rom.allocations, [(old, old + 0x1000)])
        rom.redo()
        self.assertEqual(rom.read(new, 0x1004), payload + b"new!")

    def test_failed_growth_restores_the_released_old_table(self):
        rom, old, payload = self.fixture()
        before, allocations, history = rom.data, rom.allocations.copy(), len(rom.history)
        with self.assertRaises(RomError):
            with rom.transaction("Impossible growth"):
                self.grow(rom, [(0xC0, 0)], old, 4, 1024, [b"x" * 0x2000], "fixture")
        self.assertEqual(rom.data, before)
        self.assertEqual(rom.allocations, allocations)
        self.assertEqual(len(rom.history), history)
