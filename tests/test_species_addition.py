import hashlib
import struct
import unittest
from unittest.mock import patch

import gba_tool.species_addition as addition
from gba_tool.rom import GBA_BASE, RomError, RomImage


class SpeciesAdditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = bytearray(b"\xff" * 0x2000000)
        cursor = 0x2000
        for order, (key, (base, stride)) in enumerate(addition.TABLES.items(), 1):
            data[base:base + 1200 * stride] = bytes([order]) * (1200 * stride)
            special = 0x1BC if key == "species" else None
            for index in range(addition.REFERENCE_COUNTS[key]):
                at = special if index == 0 and special is not None else cursor
                struct.pack_into("<I", data, at, GBA_BASE + base)
                cursor += 4
            for at in addition.EXCLUDED_BASE_MATCHES.get(key, ()):
                struct.pack_into("<I", data, at, GBA_BASE + base)
            for index, (at, addend) in enumerate(addition.EXTRA_REFERENCES.get(key, ())):
                struct.pack_into("<I", data, at, GBA_BASE + base + (addend if addend is not None else (index + 1) * stride))
        for at, (old, _) in addition.COUNT_PATCHES.items():
            struct.pack_into("<I", data, at, old)
        for at, (source_at, size) in addition.FIXED_NEW_BYTES.items():
            data[at:at + size] = b"\xff" * size
            data[source_at:source_at + size] = bytes(size)
        struct.pack_into("<H", data, addition.NATIONAL_MAP, 1)
        struct.pack_into("<H", data, addition.REGIONAL_MAP, 203)
        cls.source = bytes(data)
        cls.fingerprint = hashlib.sha256(cls.source).hexdigest()

    def setUp(self):
        self.fingerprint_patch = patch.object(addition, "SOURCE_SHA256", self.fingerprint)
        self.fingerprint_patch.start()
        self.addCleanup(self.fingerprint_patch.stop)
        self.rom = RomImage(self.source)
        self.manager = addition.SpeciesAddition(self.rom)

    def approve_fixture_arena(self):
        # This is synthetic test data, not a free-space claim about any game.
        self.rom.add_free_range(0x1F80000, 0x1FC0000)

    def test_new_id_has_all_nineteen_independent_rows_and_valid_resource_tags(self):
        self.approve_fixture_arena()
        self.assertEqual(self.manager.add_species(), 1200)
        self.assertTrue(self.manager.active)
        self.assertEqual(self.manager.validate(), [])
        self.assertEqual(len(self.rom.allocations), 19)
        for key, (base, stride) in addition.TABLES.items():
            relocated = self.manager.layout[key]
            self.assertNotEqual(base, relocated)
            self.assertEqual(self.rom.read(relocated, 1200 * stride), self.source[base:base + 1200 * stride])
            row = bytearray(self.source[base + stride:base + stride * 2])
            if key in ("front", "back", "normal", "shiny"):
                struct.pack_into("<H", row, 6 if key in ("front", "back") else 4, 1200)
            self.assertEqual(self.rom.read(relocated + 1200 * stride, stride), row)
        self.assertEqual(self.rom.source, self.source)

    def test_reference_classification_repoints_real_interior_refs_and_keeps_false_matches(self):
        self.approve_fixture_arena()
        self.manager.add_species()
        for key, refs in self.manager.references.items():
            for at, addend in refs.items():
                self.assertEqual(self.rom.pointer(at), self.manager.layout[key] + addend)
        for key, matches in addition.EXCLUDED_BASE_MATCHES.items():
            for at in matches:
                self.assertEqual(self.rom.read(at, 4), self.source[at:at + 4])
        self.assertEqual(self.rom.read(addition.CRY_NEW_OFFSET, 2), b"\0\0")

    def test_expansion_undo_redo_reconstructs_layout_without_side_metadata(self):
        self.approve_fixture_arena()
        self.manager.add_species()
        expanded, layout = self.rom.data, self.manager.layout
        self.rom.undo()
        self.assertFalse(self.manager.active)
        self.assertEqual(self.rom.data, self.source)
        self.assertEqual(self.manager.validate(), [])
        self.rom.redo()
        self.assertTrue(self.manager.active)
        self.assertEqual(self.manager.layout, layout)
        self.assertEqual(self.rom.data, expanded)
        self.assertEqual(self.manager.validate(), [])

    def test_no_arena_and_too_small_arena_roll_back_every_change(self):
        for grant in (False, True):
            if grant:
                self.rom.add_free_range(0x1F80000, 0x1F89000)
            with self.assertRaisesRegex(RomError, "approved free space"):
                self.manager.add_species()
            self.assertEqual(self.rom.data, self.source)
            self.assertEqual(self.rom.history, [])
            self.assertEqual(self.rom.allocations, [])

    def test_failed_field_edit_rolls_back_allocations_and_native_pointers(self):
        self.approve_fixture_arena()
        class Adapter:
            def update_record(self, *args):
                raise RomError("invalid requested field")
        self.manager.adapter = Adapter()
        with self.assertRaisesRegex(RomError, "invalid requested field"):
            self.manager.add_species({"name": "example"})
        self.assertEqual(self.rom.data, self.source)
        self.assertFalse(self.manager.active)
        self.assertEqual(self.rom.allocations, [])

    def test_count_endpoint_and_geometry_corruption_are_rejected(self):
        self.approve_fixture_arena()
        self.manager.add_species()
        self.assertEqual(struct.unpack("<I", self.rom.read(0x1D00210, 4))[0], 1201)
        self.rom.write(0x1D00210, struct.pack("<I", 1200))
        self.assertIn("native species count", self.manager.validate()[0]["message"])
        self.rom.undo()
        at = self.manager.layout["frames"] + 1200 * 4
        self.rom.write(at, bytes(4))
        self.assertIn("animation/geometry", self.manager.validate()[0]["message"])

    def test_second_id_and_unverified_source_fail_closed(self):
        self.approve_fixture_arena()
        self.manager.add_species()
        with self.assertRaisesRegex(RomError, "already active"):
            self.manager.add_species()
        other = RomImage(bytes(0xC0))
        with self.assertRaisesRegex(RomError, "exact verified"):
            addition.SpeciesAddition(other)
        self.assertEqual(other.regions, [])

    def test_prepare_does_not_write_or_approve_an_arena(self):
        plan = self.manager.prepare()
        self.assertEqual(plan["new_id"], 1200)
        self.assertEqual(len(plan["tables"]), 19)
        self.assertTrue(plan["requires_approved_arena"])
        self.assertGreater(plan["allocation_bytes"], 211000)
        self.assertEqual(self.rom.data, self.source)
        self.assertEqual(self.rom.free_ranges, [])


if __name__ == "__main__":
    unittest.main()
