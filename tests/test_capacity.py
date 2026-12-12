"""Capacity expansion regression tests against the verified local ROM.

Every project here is disposable. The approved tail range is a TEST-ONLY arena
fixture used for allocation and journal replay; its FF bytes are not evidence
that the range is safe in an emulator or on hardware.
"""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, content_config
from gba_tool.cli import execute, parser
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path

ARENA = (0x1F80000, 0x2000000)
ARENA_EVIDENCE = ("TEST-ONLY arena fixture for capacity allocation and journal replay; "
                  "FF bytes do not prove gameplay safety; never use as production evidence")
# The full four-section blueprint applied to an unmodified project, before any
# capacity work. The reviewed ability-record guard now retains IDs>=342;
# its BEQ -> BCS condition changes one byte from the original reviewed build.
SINGLE_ID_BASELINE_SHA256 = "bf0dc1d312a86875a6ec939060fe5ed65714680350dd8553ba54ca7c590cf88e"


def disposable(test_case):
    temporary = tempfile.TemporaryDirectory(prefix="gba-capacity-")
    test_case.addCleanup(temporary.cleanup)
    directory = Path(temporary.name)
    project_directory = directory / "project"
    project = Project.create(_source(test_case), project_directory)
    project.approve_free(*ARENA, ARENA_EVIDENCE)
    return project, project_directory


def _source(test_case):
    path = verified_rom_path()
    if path is None:
        raise unittest.SkipTest("Verified local Ultimate Emerald 5.5 ROM is unavailable")
    return path


class CapacityEnvelopeTests(unittest.TestCase):
    def test_measured_spare_banks_and_mapping_references(self):
        rom = RomImage.from_file(_source(self))
        self.assertEqual(rom.sha256, VERIFIED_SHA256)
        envelope = capacity.native_envelope(rom)
        self.assertEqual(envelope["spare_item_rows"], 58)
        self.assertEqual(envelope["spare_item_ids"], [800, 857])
        self.assertEqual(envelope["item_table_end"], hex(0xFCBFF4))
        self.assertEqual(envelope["spare_move_animation_words"], 92)
        self.assertEqual(envelope["spare_move_ids"], [938, 1029])
        self.assertEqual(envelope["animation_table_end"], hex(0x1D0BB18))
        self.assertEqual(envelope["move_random_maximum"], 937)
        self.assertEqual(envelope["species_count_literals"],
                         {"0x1d00210": 1199, "0x1d45340": 1199, "0x1f006dc": 1199, "0x1f01cbc": 1199})
        for name, entry in envelope["mapping_tables"].items():
            self.assertTrue(entry["reference_count_matches_review"], name)
        self.assertEqual(envelope["max_new_ids"], {"species": 120, "moves": 92, "abilities": 47, "items": 388})

    def test_unmodified_project_reports_zero_and_full_limits(self):
        rom = RomImage.from_file(_source(self))
        self.assertEqual(capacity.current_counts(rom),
                         {"species": 0, "moves": 0, "abilities": 0, "items": 0})
        self.assertEqual(capacity.total_counts(rom),
                         {"species": 1200, "moves": 938, "abilities": 342, "items": 800})

    def test_normalize_plan_accepts_json_and_rejects_unknown_categories(self):
        self.assertEqual(capacity.normalize_plan('{"species":2,"items":3}'),
                         {"species": 2, "moves": 0, "abilities": 0, "items": 3})
        self.assertEqual(capacity.normalize_plan(4),
                         {name: 4 for name in capacity.CATEGORIES})
        with self.assertRaises(RomError):
            capacity.normalize_plan({"pokemon": 4})
        with self.assertRaises(RomError):
            capacity.normalize_plan({"items": -1})
        with self.assertRaises(RomError):
            capacity.normalize_plan("{not json")


class CapacityRejectionTests(unittest.TestCase):
    def test_over_limit_and_shrink_are_refused_with_zero_writes(self):
        project, _ = disposable(self)
        source = bytes(project.rom.data)
        for plan in ({"items": 389}, {"moves": 93}, {"species": 121}, {"abilities": 48}):
            with self.assertRaises(RomError):
                capacity.apply(project, plan)
        self.assertEqual(bytes(project.rom.data), source)
        self.assertEqual(project.rom.history, [])
        capacity.apply(project, {"species": 3})
        grown = bytes(project.rom.data)
        with self.assertRaises(RomError):
            capacity.apply(project, {"species": 2})
        self.assertEqual(bytes(project.rom.data), grown)

    def test_no_change_plan_writes_nothing(self):
        project, _ = disposable(self)
        capacity.apply(project, {"items": 2})
        history = len(project.rom.history)
        with self.assertRaises(RomError):
            capacity.apply(project, {"items": 2})
        self.assertEqual(len(project.rom.history), history)


class CapacityGrowthTests(unittest.TestCase):
    def test_single_id_path_is_byte_identical_to_the_reviewed_baseline(self):
        from scripts.verify_additions import verify
        report = verify(_source(self))
        self.assertEqual(report["output_sha256"], SINGLE_ID_BASELINE_SHA256)
        self.assertTrue(report["source_unchanged"])

    def test_growth_of_all_four_categories_verifies_byte_exactly(self):
        project, _ = disposable(self)
        result = capacity.apply(project, {"species": 3, "moves": 3, "abilities": 3, "items": 3})
        self.assertEqual(result["after"], {"species": 3, "moves": 3, "abilities": 3, "items": 3})
        self.assertEqual(result["total_counts"],
                         {"species": 1203, "moves": 941, "abilities": 345, "items": 803})
        self.assertEqual(result["validation_errors"], 0)
        self.assertEqual(capacity.verify(project)["status"], "pass")
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])
        self.assertEqual(content_config.verify(project)["status"], "pass")
        self.assertEqual(project.adapter.species_count, 1203)
        self.assertEqual(project.adapter.move_count, 941)
        self.assertEqual(project.adapter.ability_count, 345)
        self.assertEqual(project.adapter.tables["items"]["count"], 803)

    def test_growth_is_one_atomic_transaction_with_undo_and_redo(self):
        project, _ = disposable(self)
        before = project.rom.data
        self.assertEqual(len(project.rom.history), 0)
        capacity.apply(project, {"species": 4, "moves": 2, "abilities": 2, "items": 3})
        self.assertEqual(len(project.rom.history), 1)
        grown = bytes(project.rom.data)
        label = project.rom.undo()
        self.assertTrue(label.startswith("Expand capacity"))
        self.assertEqual(capacity.current_counts(project.rom),
                         {"species": 0, "moves": 0, "abilities": 0, "items": 0})
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, [])
        self.assertEqual(project.rom.recycled_ranges, [])
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])
        self.assertEqual(project.rom.redo(), label)
        self.assertEqual(bytes(project.rom.data), grown)
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])

    def test_bootstrap_only_is_one_transaction(self):
        project, _ = disposable(self)
        before = project.rom.data
        result = capacity.apply(project, {name: 1 for name in capacity.CATEGORIES})
        self.assertEqual(result["before"], {name: 0 for name in capacity.CATEGORIES})
        self.assertEqual(len(project.rom.history), 1)
        self.assertEqual(project.rom.history[0].label, result["transaction"])
        project.rom.undo()
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, [])

    def test_growth_failure_rolls_back_bootstraps_and_allocations(self):
        project, _ = disposable(self)
        before = project.rom.data
        grow_moves = capacity._grow_moves

        def fail_after_growth(*args):
            grow_moves(*args)
            self.assertEqual(capacity.current_counts(project.rom),
                             {"species": 4, "moves": 2, "abilities": 1, "items": 1})
            self.assertTrue(project.rom.allocations)
            raise RomError("forced growth failure")

        with patch.object(capacity, "_grow_moves", side_effect=fail_after_growth):
            with self.assertRaisesRegex(RomError, "forced growth failure"):
                capacity.apply(project, {"species": 4, "moves": 2, "abilities": 2, "items": 3})
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, [])
        self.assertEqual(project.rom.recycled_ranges, [])
        self.assertEqual(project.rom.history, [])
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])

    def test_growth_failure_rolls_back_automatic_source_recovery(self):
        with tempfile.TemporaryDirectory(prefix="gba-capacity-recovery-") as tmp:
            project = Project.create(_source(self), Path(tmp) / "project")
            before = project.rom.data

            def fail_after_bootstrap(*args):
                self.assertTrue(project.space_recovery.active)
                self.assertTrue(project.rom.allocations)
                self.assertTrue(project.rom.recycled_ranges)
                raise RomError("forced recovery failure")

            with patch.object(capacity, "_grow_species", side_effect=fail_after_bootstrap):
                with self.assertRaisesRegex(RomError, "forced recovery failure"):
                    capacity.apply(project, {"species": 2})
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, [])
            self.assertEqual(project.rom.recycled_ranges, [])
            self.assertEqual(project.rom.history, [])
            self.assertFalse(project.space_recovery.active)

    def test_save_and_reopen_replays_capacity_state_from_bytes(self):
        project, directory = disposable(self)
        capacity.apply(project, {"species": 3, "moves": 2, "abilities": 2, "items": 4})
        project.adapter.update_record("species", 1202, {"name": "扩展种2"})
        project.adapter.update_record("items", 802, {"name": "扩展道2"})
        expected = bytes(project.rom.data)
        project.save()
        reopened = Project.open(directory)
        self.assertEqual(bytes(reopened.rom.data), expected)
        self.assertEqual(capacity.current_counts(reopened.rom),
                         {"species": 3, "moves": 2, "abilities": 2, "items": 4})
        self.assertEqual(reopened.adapter.get_record("species", 1202)["name"], "扩展种2")
        self.assertEqual(reopened.adapter.get_record("items", 802)["name"], "扩展道2")
        self.assertEqual([i for i in reopened.validate() if i["severity"] == "error"], [])

    def test_every_extra_id_is_readable_and_editable(self):
        project, _ = disposable(self)
        capacity.apply(project, {"species": 3, "moves": 3, "abilities": 3, "items": 3})
        checks = (("species", 1201, "改名种"), ("moves", 939, "改名招"),
                  ("abilities", 343, "改名特"), ("items", 801, "改名道"))
        for table, index, name in checks:
            self.assertTrue(project.adapter.get_record(table, index)["name"])
            project.adapter.update_record(table, index, {"name": name})
            self.assertEqual(project.adapter.get_record(table, index)["name"], name)
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])

    def test_large_growth_stays_within_measured_banks(self):
        project, _ = disposable(self)
        capacity.apply(project, {"species": 8, "moves": 8, "abilities": 8, "items": 8})
        self.assertEqual(capacity.verify(project)["summary"]["failed"], 0)
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])

    def test_verify_detects_a_tampered_count_literal(self):
        project, _ = disposable(self)
        capacity.apply(project, {"species": 2})
        self.assertEqual(capacity.verify(project)["status"], "pass")
        project.rom.write(0x1D00210, b"\xaf\x04\x00\x00")
        result = capacity.verify(project)
        self.assertEqual(result["status"], "fail")
        self.assertTrue(any(row["check"] == "species count literals" and row["status"] == "fail"
                            for row in result["checks"]))


class CapacityCliTests(unittest.TestCase):
    def test_capacity_report_and_plan_are_read_only(self):
        project, directory = disposable(self)
        project.save()
        args = parser().parse_args(["capacity", str(directory)])
        report = execute(args)
        self.assertEqual(report["new_id_counts"],
                         {"species": 0, "moves": 0, "abilities": 0, "items": 0})
        self.assertEqual(report["max_new_ids"]["items"], 388)
        args = parser().parse_args(["capacity", str(directory), "--data", '{"items":389}'])
        planned = execute(args)
        self.assertTrue(planned["plan_errors"])
        self.assertEqual(project.rom.history, [])

    def test_capacity_apply_and_verify_through_cli(self):
        project, directory = disposable(self)
        project.save()
        args = parser().parse_args(["capacity", str(directory), "--data",
                                    '{"species":2,"moves":2,"abilities":2,"items":2}', "--apply"])
        result = execute(args)
        self.assertEqual(result["after"], {"species": 2, "moves": 2, "abilities": 2, "items": 2})
        reopened = Project.open(directory)
        self.assertEqual(capacity.current_counts(reopened.rom), result["after"])
        args = parser().parse_args(["capacity", str(directory), "--verify"])
        self.assertEqual(execute(args)["status"], "pass")

    def test_apply_requires_plan(self):
        project, directory = disposable(self)
        project.save()
        args = parser().parse_args(["capacity", str(directory), "--apply"])
        with self.assertRaises(RomError):
            execute(args)


if __name__ == "__main__":
    unittest.main()
