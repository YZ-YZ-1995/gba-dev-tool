"""Table moves reject unreviewed pointers before altering any bytes."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.table_compaction import OwnedTableCompaction


@unittest.skipUnless(verified_rom_path(), "verified source ROM is unavailable")
class TableCompactionClosureTests(unittest.TestCase):
    def setUp(self):
        self.rom = RomImage.from_file(verified_rom_path())
        self.rom.add_free_range(0x1F80000, 0x1F88000)  # synthetic fixture arena only
        self.table = self.rom.allocate(8, at=0x1F80004)
        self.rom.write(self.table, b"12345678")
        self.holder = self.rom.allocate(12)
        self.rom.write_pointer(self.holder, self.table)
        self.manager = OwnedTableCompaction(SimpleNamespace(rom=self.rom))

    def plan(self, target):
        return {"possible": True, "identity_guards": [], "moves": [{
            "label": "fixture", "start": self.table, "end": self.table + 8,
            "target": target, "references": {self.holder: 0}}]}

    def test_known_reference_moves_with_table_and_undo_redo(self):
        before = self.rom.data
        with patch.object(self.manager, "prepare", return_value=self.plan(0x1F81000)):
            self.manager.compact(8)
        self.assertEqual(self.rom.pointer(self.holder), 0x1F81000)
        self.assertEqual(self.rom.read(0x1F81000, 8), b"12345678")
        after = self.rom.data
        self.rom.undo()
        self.assertEqual(self.rom.data, before)
        self.rom.redo()
        self.assertEqual(self.rom.data, after)

    def test_unaligned_interior_reference_refuses_and_rolls_back_outer_transaction(self):
        self.rom.write_pointer(self.holder + 5, self.table + 1)
        before = (self.rom.data, self.rom.allocations.copy(), self.rom.recycled_ranges.copy(),
                  self.rom.history.copy())
        with patch.object(self.manager, "prepare", return_value=self.plan(0x1F81000)):
            with self.assertRaisesRegex(RomError, "unclassified reference"):
                with self.rom.transaction("Outer allocation"):
                    self.rom.write(self.holder + 10, b"x")
                    self.manager.compact(8)
        self.assertEqual((self.rom.data, self.rom.allocations, self.rom.recycled_ranges,
                          self.rom.history), before)

    def test_same_address_allows_unclassified_reference(self):
        self.rom.write_pointer(self.holder + 5, self.table + 1)
        with patch.object(self.manager, "prepare", return_value=self.plan(self.table)):
            self.manager.compact(8)
        self.assertEqual(self.rom.pointer(self.holder + 5), self.table + 1)
        self.assertEqual(self.rom.read(self.table, 8), b"12345678")


if __name__ == "__main__":
    unittest.main()
