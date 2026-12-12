"""Joint artwork packing preserves native payloads and typed embedded pointers."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import asset_layout
from gba_tool.asset_layout import OwnedAssetLayout, _level_bytes, _reviewed_non_pointer_literals, _pack_typed
from gba_tool.capacity import apply as grow_capacity
from gba_tool.project import Project
from gba_tool.resources import ResourceError
from gba_tool.rom_profiles import verified_rom_path


class TypedPackingTests(unittest.TestCase):
    def test_retired_bank_is_available_for_art_but_never_learning_payloads(self):
        holes = [(0x100, 0x130), (0x200, 0x210)]
        owners = [{"label": "art.1200.icon", "start": 0, "end": 48},
                  {"label": "level.1200", "start": 0, "end": 12}]
        placements = _pack_typed(owners, holes, {"level": [(0x100, 0x130)]})
        self.assertEqual([(row["label"], at) for row, at in placements],
                         [("art.1200.icon", 0x100), ("level.1200", 0x200)])
        self.assertIsNone(_pack_typed([{"label": "level.1200", "start": 0, "end": 20}],
                                      holes, {"level": [(0x100, 0x130)]}))


@unittest.skipUnless(verified_rom_path(), "verified source ROM is unavailable")
class AssetLayoutTests(unittest.TestCase):
    def project(self):
        temporary = tempfile.TemporaryDirectory(prefix="gba-art-layout-")
        self.addCleanup(temporary.cleanup)
        project = Project.create(verified_rom_path(), Path(temporary.name) / "project")
        project.approve_free(0x1F80000, 0x2000000, "TEST ONLY joint art layout arena")
        grow_capacity(project, {"species": 3})
        for species in (1200, 1201, 1202):
            project.adapter.update_record("level_up", species, {"moves": [
                {"level": 1, "move": 33}, {"level": 7, "move": 45},
                {"level": 12, "move": 98}]})
        return project

    def old_resources(self, project):
        result = {}
        for kind in ("front_sprite", "back_sprite", "normal_palette", "shiny_palette", "icon"):
            for species in range(1200):
                try:
                    asset = project.resources._asset(species, kind)
                    result[kind, species] = hashlib.sha256(asset["data"]).hexdigest()
                except ValueError as error:
                    result[kind, species] = str(error)
        return result

    def state(self, project):
        rom = project.rom
        return (rom.data, rom.allocations.copy(), rom.recycled_ranges.copy(),
                rom.history.copy(), rom.future.copy(), rom.regions.copy())

    def test_reviewed_literals_require_exact_source_blocks_and_fixed_audit(self):
        project = self.project()
        classified = _reviewed_non_pointer_literals(project)
        self.assertEqual(len(classified), 9)
        self.assertNotIn(0x162BED7, classified)
        # A changed sample byte outside the coincidental 4-byte word invalidates
        # the ownership fingerprint too; the literal alone is insufficient.
        sample = 0x7224B8 + 20
        project.rom.authorize(sample, sample + 1, "TEST ONLY modified native sample")
        with project.rom.transaction("Edit sampled data for rejection test"):
            project.rom.write(sample, bytes([project.rom.read(sample, 1)[0] ^ 1]))
        with self.assertRaisesRegex(ValueError, "data block changed"):
            _reviewed_non_pointer_literals(project)
        project.rom.undo()
        self.assertEqual(_reviewed_non_pointer_literals(project), classified)
        with tempfile.TemporaryDirectory() as directory:
            wrong = Path(directory) / "changed-audit.json"
            wrong.write_bytes(asset_layout.LITERAL_AUDIT.read_bytes() + b"\n")
            with patch.object(asset_layout, "LITERAL_AUDIT", wrong):
                with self.assertRaisesRegex(ValueError, "audit SHA-256"):
                    _reviewed_non_pointer_literals(project)

    def test_other_allocation_interior_pointer_keeps_complete_table_fixed(self):
        project = self.project()
        species_table = project.species_addition.offset("species")
        target = species_table + 4
        with project.rom.transaction("Independent user allocation with interior table pointer"):
            literal = project.rom.allocate(5)
            project.rom.write(literal, b"\x17" + (target + 0x8000000).to_bytes(4, "little"))
        mapping = {"SPECIES_SPRIGATITO": 1200, "SPECIES_FUECOCO": 1201}
        layout = OwnedAssetLayout(project)
        plan = layout.prepare(mapping, level_species=[1200, 1201, 1202])
        self.assertTrue(plan["possible"])
        self.assertIn({"at": literal + 1, "target": target, "owner_start": species_table},
                      plan["unclassified_table_literals_kept_fixed"])
        self.assertIn("species.species", [row["label"] for row in plan["fixed_table_owners"]])
        self.assertNotIn("species.species", [row["label"] for row in plan["placements"]])
        layout.apply(mapping, level_species=[1200, 1201, 1202])
        self.assertEqual(project.species_addition.offset("species"), species_table)
        self.assertEqual(project.rom.pointer(literal + 1), target)
        self.assertIn((literal, literal + 5), project.rom.allocations)

    def test_three_real_assets_embedded_cells_rollback_reopen_undo(self):
        project = self.project()
        mapping = {"SPECIES_SPRIGATITO": 1200, "SPECIES_FUECOCO": 1201, "SPECIES_QUAXLY": 1202}
        levels = _level_bytes(project)
        old = self.old_resources(project)
        layout = OwnedAssetLayout(project)
        plan = layout.prepare(mapping, level_species=[1200, 1201, 1202])
        self.assertTrue(plan["possible"])
        self.assertEqual(len(plan["asset_requests"]), 15)
        self.assertEqual(plan["asset_bytes"], 7991)
        self.assertEqual(plan["new_source_authorizations"], 0)
        self.assertEqual(plan["unclassified_literals_kept_fixed"], [])
        self.assertEqual(len([row for row in plan["placements"] if row["label"].startswith("level.")]), 3)
        before = self.state(project)
        replace = project.resources._replace
        calls = 0

        def fail_last(species, kind, decoded, encoded=None):
            nonlocal calls
            calls += 1
            if calls == 15:
                raise ResourceError("injected third icon failure")
            return replace(species, kind, decoded, encoded)

        with patch.object(project.resources, "_replace", fail_last):
            with self.assertRaisesRegex(ResourceError, "third icon"):
                layout.apply(mapping, level_species=[1200, 1201, 1202])
        self.assertEqual(calls, 15)
        self.assertEqual(self.state(project), before)
        result = layout.apply(mapping, level_species=[1200, 1201, 1202])
        self.assertTrue(result["all_level_payloads_preserved"])
        self.assertEqual(_level_bytes(project), levels)
        self.assertEqual(self.old_resources(project), old)
        expected = project.rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, expected)
        self.assertEqual(_level_bytes(reopened), levels)
        self.assertEqual(self.old_resources(reopened), old)
        self.assertEqual([row for row in reopened.validate() if row["severity"] == "error"], [])
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, before[0])
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, expected)

    def test_unknown_literal_keeps_owner_fixed_and_known_suffix_tracks_parent(self):
        project = self.project()
        rom, adapter = project.rom, project.adapter
        table = adapter.species_offset("level_up")
        first, second = rom.pointer(table + 1200 * 4), rom.pointer(table + 1201 * 4)
        second_end = adapter._read_levels(second)[1]
        third = rom.pointer(table + 1202 * 4)
        with rom.transaction("Known suffix and unrelated literal owner"):
            rom.write_pointer(table + 1201 * 4, first + 3)
            rom.release(second, second_end)
            literal = rom.allocate(5)
            rom.write(literal, b"\x07" + (third + 0x8000000).to_bytes(4, "little"))
        before = _level_bytes(project)
        mapping = {"SPECIES_SPRIGATITO": 1200}
        layout = OwnedAssetLayout(project)
        plan = layout.prepare(mapping, level_species=[1200, 1201, 1202])
        self.assertTrue(plan["possible"])
        self.assertEqual(plan["unclassified_literals_kept_fixed"], [{
            "at": literal + 1, "target": third, "owner_start": third}])
        moved = [row for row in plan["placements"] if row["label"].startswith("level.")]
        self.assertEqual(len(moved), 1)
        self.assertEqual(set(moved[0]["references"]), {table + 1200 * 4, table + 1201 * 4})
        state = self.state(project)
        # This hand-made allocated suffix is outside the complete adapter's
        # verified-owner model; it must roll back instead of being called valid.
        with self.assertRaisesRegex(ValueError, "level_up\\[1201\\]"):
            layout.apply(mapping, level_species=[1200, 1201, 1202])
        self.assertEqual(self.state(project), state)
        with project.rom.transaction("Share one complete verified list"):
            project.rom.write_pointer(table + 1201 * 4, project.rom.pointer(table + 1200 * 4))
        before = _level_bytes(project)
        layout.apply(mapping, level_species=[1200, 1201, 1202])
        self.assertEqual(_level_bytes(project), before)
        table = adapter.species_offset("level_up")
        self.assertEqual(rom.pointer(table + 1201 * 4), rom.pointer(table + 1200 * 4))
        self.assertEqual(rom.pointer(literal + 1), third)
        self.assertEqual(rom.pointer(table + 1202 * 4), third)


if __name__ == "__main__":
    unittest.main()
