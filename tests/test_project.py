import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool.project import Project, _save_lock, encode_journal, journal_entry
from gba_tool.rom import RomError
from gba_tool import patches


class FixtureAdapter:
    name = "test adapter"
    tables = {"species": {"count": 2, "fields": ["hp"]}}

    def __init__(self, rom):
        self.rom = rom
        rom.authorize(192, 194, "verified synthetic table")

    def _sync_layout(self):
        pass

    def get_record(self, table, index):
        if table != "species" or type(index) is not int or not 0 <= index < 2:
            raise ValueError("bad record")
        return {"id": index, "hp": self.rom.read(192 + index, 1)[0]}

    def records(self, table):
        return [self.get_record(table, i) for i in range(2)]

    def update_record(self, table, index, fields):
        self.get_record(table, index)
        if set(fields) - {"hp"}:
            raise ValueError("unknown field")
        if "hp" in fields:
            hp = fields["hp"]
            if type(hp) is not int or not 1 <= hp <= 255:
                raise ValueError("bad hp")
            self.rom.write(192 + index, bytes([hp]))

    def validate(self):
        return []


class FixtureRecovery:
    def __init__(self, rom):
        self.rom = rom
        self.authorizations = 0

    @property
    def active(self):
        return bool(self.rom.recycled_ranges)

    def authorize_owned(self):
        self.rom.authorize(200, 224, "verified synthetic retired payload")
        self.authorizations += 1

    def activate(self):
        self.authorize_owned()
        self.rom.recycle(200, 224)

    def validate(self):
        return []


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "original.gba"
        self.source.write_bytes(bytes([255]) * 512)
        self.initial_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.factory = patch("gba_tool.adapters.detect_adapter", FixtureAdapter)
        self.factory.start()
        self.addCleanup(self.factory.stop)
        resources = patch("gba_tool.resource_manager.ResourceManager")
        resource_mock = resources.start()
        resource_mock.return_value.write_regions = []
        resource_mock.return_value.validate.return_value = []
        self.addCleanup(resources.stop)
        cries = patch("gba_tool.cries.CryManager")
        cries.start().return_value.validate.return_value = []
        self.addCleanup(cries.stop)
        for module in ("native_dex_packed", "native_dex_number_format"):
            validate_dex = patch(f"gba_tool.{module}.validate", return_value=[])
            validate_dex.start()
            self.addCleanup(validate_dex.stop)
        self.project = Project.create(self.source, self.directory / "project")

    def install_recovery(self):
        original_init = Project.__init__

        def initialize(project, *args):
            original_init(project, *args)
            project.space_recovery = FixtureRecovery(project.rom)

        factory = patch.object(Project, "__init__", initialize)
        factory.start()
        self.addCleanup(factory.stop)
        self.project.space_recovery = FixtureRecovery(self.project.rom)
        return self.project.space_recovery

    def test_backup_save_reopen_undo_redo(self):
        p = self.project
        p.adapter.update_record("species", 0, {"hp": 80})
        p.save()
        p.adapter.update_record("species", 1, {"hp": 90})
        p.rom.undo()
        p.save()
        phases = []
        reopened = Project.open(p.directory, progress=phases.append)
        self.assertTrue(any("0/1" in phase for phase in phases))
        self.assertIn("SHA-256", phases[-1])
        self.assertEqual(reopened.adapter.get_record("species", 0)["hp"], 80)
        self.assertEqual(reopened.adapter.get_record("species", 1)["hp"], 255)
        reopened.rom.redo()
        self.assertEqual(reopened.adapter.get_record("species", 1)["hp"], 90)
        self.assertTrue(list((p.directory / "history").glob("*.json")))
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.initial_hash)

    def test_fork_copies_saved_journal_and_redo_without_touching_source(self):
        from gba_tool.cli import execute, parser

        project = self.project
        project.adapter.update_record("species", 0, {"hp": 80})
        project.adapter.update_record("species", 1, {"hp": 90})
        project.rom.undo()
        manifest = project.save()
        original = manifest.read_bytes()
        branch = self.directory / "branch"
        result = execute(parser().parse_args(["fork", str(project.directory), str(branch)]))
        self.assertEqual(result["project"], str(branch.resolve()))
        self.assertEqual((branch / "project.json").read_bytes(), original)
        self.assertEqual({entry.name for entry in branch.iterdir()}, {"base.gba", "project.json"})
        forked = Project.open(branch)
        forked.rom.redo()
        forked.save()
        self.assertEqual(forked.adapter.get_record("species", 1)["hp"], 90)
        self.assertEqual(manifest.read_bytes(), original)
        with self.assertRaises(FileExistsError):
            project.fork(branch)
        with self.assertRaises(RomError):
            project.fork(project.directory / "nested")

    def test_fork_rejects_stale_project(self):
        stale = Project.open(self.project.directory)
        self.project.adapter.update_record("species", 0, {"hp": 80})
        self.project.save()
        branch = self.directory / "branch"
        with self.assertRaisesRegex(RomError, "reopen"):
            stale.fork(branch)
        self.assertFalse(branch.exists())

    def test_allocation_replays_and_undoes(self):
        p = self.project
        p.approve_free(256, 300, "synthetic fixture has no references")
        with p.rom.transaction("payload"):
            at = p.rom.allocate(10)
            p.rom.write(at, b"0123456789")
        p.save()
        reopened = Project.open(p.directory)
        self.assertEqual(reopened.rom.read(at, 10), b"0123456789")
        reopened.rom.undo()
        self.assertEqual(reopened.rom.allocations, [])
        reopened.save()
        reopened = Project.open(p.directory)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.read(at, 10), b"0123456789")

    def test_shared_snapshots_roundtrip_legacy_and_redo(self):
        p = self.project
        p.approve_free(256, 320, "synthetic fixture arena")
        with p.rom.transaction("two ranges"):
            p.rom.allocate(4, at=256)
            p.rom.allocate(4, at=280)
        p.adapter.update_record("species", 0, {"hp": 75})
        p.rom.undo()
        p.save()
        path = p.directory / "project.json"
        compact = json.loads(path.read_bytes())
        self.assertEqual(compact["format"], 2)
        self.assertEqual(compact["range_snapshots"], [[[256, 260], [280, 284]]])
        self.assertEqual(compact["future"][0]["allocations_after"], 0)
        expected = Project.open(p.directory)
        expected.rom.redo()
        self.assertEqual(expected.adapter.get_record("species", 0)["hp"], 75)
        legacy = {**compact, "format": 1}
        del legacy["range_snapshots"]
        for section in ("history", "future"):
            legacy[section] = [journal_entry(compact, raw) for raw in compact[section]]
        self.assertEqual(json.loads(encode_journal(legacy)), compact)
        path.write_text(json.dumps(legacy), encoding="utf-8")
        reopened = Project.open(p.directory)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, expected.rom.data)
        for ref in (True, -1, 1):
            with self.subTest(ref=ref), self.assertRaisesRegex(RomError, "snapshot"):
                journal_entry(compact, {"allocations_after": ref})

    def test_save_limit_checked_before_replacing_or_backing_up(self):
        p = self.project
        path = p.directory / "project.json"
        before = path.read_bytes()
        p.adapter.update_record("species", 0, {"hp": 75})
        with patch("gba_tool.project.MAX_JOURNAL_BYTES", len(before)):
            with self.assertRaisesRegex(RomError, "too large"):
                p.save()
            Project.open(p.directory)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((p.directory / "history").exists())

    def test_busy_or_stale_writer_preserves_first_save(self):
        first = self.project
        second = Project.open(first.directory)
        first.adapter.update_record("species", 0, {"hp": 80})
        second.adapter.update_record("species", 1, {"hp": 90})
        with _save_lock(first.directory), self.assertRaisesRegex(RomError, "saving"):
            first.save()
        first.save()
        first.save()
        with self.assertRaisesRegex(RomError, "其他窗口"):
            second.save()
        reopened = Project.open(first.directory)
        self.assertEqual(reopened.adapter.get_record("species", 0)["hp"], 80)
        self.assertEqual(reopened.adapter.get_record("species", 1)["hp"], 255)
        self.assertEqual(len(list((first.directory / "history").glob("*.json"))), 1)

    def test_import_atomic_and_roundtrip_json_csv(self):
        p = self.project
        for extension in ("json", "csv"):
            output = self.directory / f"species.{extension}"
            p.export_table("species", output)
            self.assertEqual(p.import_table("species", output), 2)
        document = json.loads((self.directory / "species.json").read_text(encoding="utf-8"))
        document["records"][0]["hp"] = 20
        document["records"][1]["hp"] = -1
        invalid = self.directory / "invalid.json"
        invalid.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaises(ValueError):
            p.import_table("species", invalid)
        self.assertEqual(p.adapter.get_record("species", 0)["hp"], 255)
        self.assertEqual(p.rom.history, [])
        document["records"][1]["hp"] = 30
        invalid.write_text(json.dumps(document), encoding="utf-8")
        p.import_table("species", invalid)
        self.assertEqual(len(p.rom.history), 1)
        p.rom.undo()
        self.assertEqual(bytes(p.rom.data), p.rom.source)

    def test_corrupt_backup_journal_and_fingerprint_blocked(self):
        p = self.project
        p.adapter.update_record("species", 0, {"hp": 10})
        p.save()
        path = p.directory / "project.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["history"][0]["changes"][0]["offset"] = 0
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(ValueError):
            Project.open(p.directory)
        (p.directory / "base.gba").write_bytes(b"A" * 512)
        with self.assertRaises(ValueError):
            p.save()
        self.assertTrue(any(i["severity"] == "error" for i in p.validate()))

    def test_build_and_patch_leave_source_untouched(self):
        p = self.project
        p.adapter.update_record("species", 0, {"hp": 25})
        output = self.directory / "built.gba"
        p.build(output)
        self.assertEqual(output.read_bytes()[192], 25)
        self.assertTrue(Path(str(output) + ".build.json").exists())
        for protected in (self.source, p.directory / "base.gba", output):
            with self.assertRaises(RomError):
                p.build(protected)
        for kind in ("bps", "ips"):
            target = self.directory / f"changes.{kind}"
            p.create_patch(target, kind)
            p.rom.undo()
            p.apply_patch(target)
            self.assertEqual(p.adapter.get_record("species", 0)["hp"], 25)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.initial_hash)

    def test_build_reuses_validation_result_and_blocks_errors(self):
        output = self.directory / "validated.gba"
        warning = {"severity": "warning", "message": "fixture warning"}
        with patch.object(self.project, "validate", return_value=[warning]) as validate:
            self.project.build(output)
        validate.assert_called_once_with()
        report = json.loads(Path(str(output) + ".build.json").read_text(encoding="utf-8"))
        self.assertEqual(report["validation"], [warning])
        blocked = self.directory / "blocked.gba"
        with patch.object(self.project, "validate", return_value=[
                {"severity": "error", "message": "fixture error"}]) as validate:
            with self.assertRaisesRegex(RomError, "Build blocked: fixture error"):
                self.project.build(blocked)
        validate.assert_called_once_with()
        self.assertFalse(blocked.exists())
        self.assertFalse(Path(str(blocked) + ".build.json").exists())

    def test_patch_to_unknown_region_rolls_back(self):
        p = self.project
        target = bytearray(p.rom.source)
        target[192] = 50
        target[300] = 10
        path = self.directory / "unknown.bps"
        path.write_bytes(patches.create_bps(p.rom.source, bytes(target)))
        with self.assertRaises(RomError):
            p.apply_patch(path)
        self.assertEqual(bytes(p.rom.data), p.rom.source)
        self.assertEqual(p.rom.history, [])

    def test_bps_metadata_restores_only_preapproved_allocations(self):
        p = self.project
        p.approve_free(256, 320, "synthetic fixture owned arena")
        with p.rom.transaction("allocated fixture"):
            at = p.rom.allocate(10)
            p.rom.write(at, b"0123456789")
        output = p.create_patch(self.directory / "allocated.bps")
        expected = p.rom.data
        p.rom.undo()
        p.apply_patch(output)
        self.assertEqual(p.rom.allocations, [(256, 266)])
        self.assertEqual(p.rom.data, expected)
        p.save()
        reopened = Project.open(p.directory)
        self.assertEqual(reopened.rom.data, expected)
        reopened.rom.undo()
        self.assertEqual(reopened.rom.allocations, [])
        fresh = Project.create(self.source, self.directory / "fresh")
        with self.assertRaisesRegex(RomError, "approved free"):
            fresh.apply_patch(output)
        self.assertEqual(fresh.rom.data, fresh.rom.source)
        self.assertEqual(fresh.rom.allocations, [])
        self.assertEqual(fresh.rom.history, [])

    def test_bps_allocation_metadata_cannot_claim_unapproved_or_overlapping_regions(self):
        p = self.project
        p.approve_free(256, 320, "synthetic fixture owned arena")
        for allocations in ([[200, 210]], [[256, 266], [260, 270]], [[256, True]], [[-1, 3]]):
            with self.subTest(allocations=allocations):
                metadata = json.dumps({"format": "gba-project-patch-1", "source_sha256": p.rom.sha256,
                                       "target_sha256": p.rom.sha256, "allocations": allocations}).encode()
                path = self.directory / "bad-allocations.bps"
                path.write_bytes(patches.create_bps(p.rom.source, p.rom.source, metadata))
                with self.assertRaises(RomError):
                    p.apply_patch(path)
                self.assertEqual(p.rom.data, p.rom.source)
                self.assertEqual(p.rom.allocations, [])

    def test_csv_unknown_column_rejected(self):
        path = self.directory / "bad.csv"
        path.write_text("id,hp,unknown\n0,20,null\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.project.import_table("species", path)

    def test_copy_record_transaction_save_and_undo(self):
        p = self.project
        p.adapter.update_record("species", 0, {"hp": 80})
        p.adapter.update_record("species", 1, {"hp": 90})
        before = len(p.rom.history)
        self.assertEqual(p.copy_record("species", 0, 1), {"id": 1, "hp": 80})
        self.assertEqual(len(p.rom.history), before + 1)
        p.save()
        reopened = Project.open(p.directory)
        reopened.rom.undo()
        self.assertEqual(reopened.adapter.get_record("species", 1)["hp"], 90)
        self.assertEqual(reopened.adapter.get_record("species", 0)["hp"], 80)
        reopened.rom.redo()
        self.assertEqual(reopened.adapter.get_record("species", 1)["hp"], 80)

    def test_copy_invalid_record_and_noop(self):
        p = self.project
        p.copy_record("species", 0, 1)
        self.assertEqual(p.rom.history, [])
        p.copy_record("species", 0, 0)
        with self.assertRaises(ValueError):
            p.copy_record("species", 0, 2)
        self.assertEqual(bytes(p.rom.data), p.rom.source)

    def test_recycled_pool_replays_with_before_state_and_future(self):
        p = self.project
        recovery = self.install_recovery()
        recovery.authorize_owned()
        with p.rom.transaction("retire edited payload and replace"):
            p.rom.write(200, b"old payload")
            p.rom.recycle(200, 224)
            at = p.rom.allocate(10)
            p.rom.write(at, b"newpayload")
        expected = p.rom.data
        p.save()
        manifest = json.loads((p.directory / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["history"][0]["recycled_before"], [])
        self.assertEqual(manifest["history"][0]["recycled_after"], [[200, 224]])
        reopened = Project.open(p.directory)
        self.assertEqual(reopened.rom.data, expected)
        self.assertEqual(reopened.rom.recycled_ranges, [(200, 224)])
        self.assertEqual(reopened.space_recovery.authorizations, 1)
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, reopened.rom.source)
        self.assertEqual(reopened.rom.recycled_ranges, [])
        reopened.save()
        reopened = Project.open(p.directory)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, expected)
        self.assertEqual(reopened.rom.allocations, [(200, 210)])
        self.assertFalse([i for i in reopened.validate() if i["severity"] == "error"])

    def test_legacy_journal_without_recycled_fields_opens(self):
        p = self.project
        p.adapter.update_record("species", 0, {"hp": 75})
        p.save()
        path = p.directory / "project.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for entry in manifest["history"]:
            entry.pop("recycled_before")
            entry.pop("recycled_after")
        path.write_text(json.dumps(manifest), encoding="utf-8")
        reopened = Project.open(p.directory)
        self.assertEqual(reopened.adapter.get_record("species", 0)["hp"], 75)
        self.assertEqual(reopened.rom.recycled_ranges, [])

    def test_transient_allocations_replay_with_undo_and_persistent_redo(self):
        p = self.project
        p.approve_free(256, 320, "synthetic fixture arena")
        with p.rom.transaction("replace temporary allocation"):
            p.rom.allocate(8, at=288)
            p.rom.write(288, b"scratch!")
            p.rom.release(288, 296)
            p.rom.allocate(4, at=256)
            p.rom.write(256, b"data")
        expected = p.rom.data
        self.assertFalse([issue for issue in p.rom.validate() if issue["severity"] == "error"])
        p.save()
        reopened = Project.open(p.directory)
        self.assertEqual(reopened.rom.data, expected)
        self.assertEqual(reopened.rom.allocations, [(256, 260)])
        self.assertEqual(len(reopened.rom.history), 1)
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, p.rom.source)
        reopened.save()
        reopened = Project.open(p.directory)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, expected)
        self.assertFalse([issue for issue in reopened.rom.validate() if issue["severity"] == "error"])

    def test_allocation_events_cannot_forge_permissions_or_skip_clearing(self):
        p = self.project
        p.approve_free(256, 320, "synthetic fixture arena")
        with p.rom.transaction("temporary allocation"):
            p.rom.allocate(8, at=288)
            p.rom.write(288, b"scratch!")
            p.rom.release(288, 296)
        entry = json.loads(json.dumps(p._serialize(p.rom.history[-1])))
        p.rom.undo()
        for events in (None, [], [[True, "allocate", 288, 296]], [[0, "unknown", 288, 296]],
                       [[0, "allocate", -1, 8]], [[0, "allocate", 200, 208]],
                       [[0, "allocate", 288, 296], [0, "allocate", 292, 300]],
                       [[1, "allocate", 288, 296], [2, "release", 288, 296]],
                       [[0, "allocate", 288, 296], [1, "release", 288, 296]],
                       [[0, "allocate", 288, 296]],
                       [[2, "release", 288, 296], [0, "allocate", 288, 296]]):
            with self.subTest(events=events), self.assertRaises(RomError):
                p._replay({**entry, "allocation_events": events})
            self.assertEqual(p.rom.data, p.rom.source)
            self.assertEqual(p.rom.allocations, [])
            self.assertEqual(p.rom.recycled_ranges, [])
            self.assertEqual(p.rom.history, [])

    def test_recycled_journal_rejects_unknown_overlapping_and_shrinking_pools(self):
        p = self.project
        self.install_recovery().authorize_owned()
        p.approve_free(256, 280, "synthetic separate arena")
        for retired in (None, [[200, True]], [[199, 204]], [[256, 264]],
                        [[200, 212], [208, 224]], [[216, 224], [200, 208]]):
            with self.subTest(retired=retired):
                with self.assertRaises(RomError):
                    p._replay({"label": "forged", "allocations_before": [], "allocations_after": [],
                               "recycled_before": [], "recycled_after": retired, "changes": []})
                self.assertEqual(p.rom.recycled_ranges, [])
                self.assertEqual(p.rom.data, p.rom.source)
        p.rom.recycle(200, 208)
        entry = {"label": "forged shrink", "allocations_before": [], "allocations_after": [],
                 "recycled_before": [], "recycled_after": [[202, 208]], "changes": []}
        with self.assertRaisesRegex(RomError, "journal"):
            p._replay(entry)
        entry["recycled_before"] = [[200, 208]]
        with self.assertRaisesRegex(RomError, "discard"):
            p._replay(entry)
        p.rom.recycle(216, 224)
        p._check_recycled([[200, 224]])

    def test_bps_restores_recycled_pool_without_approving_source_ff(self):
        p = self.project
        recovery = self.install_recovery()
        with p.rom.transaction("recycle and allocate"):
            recovery.activate()
            at = p.rom.allocate(10)
            p.rom.write(at, b"newpayload")
        expected = p.rom.data
        output = p.create_patch(self.directory / "recycled.bps")
        metadata = json.loads(patches.read_bps_metadata(output.read_bytes()))
        self.assertEqual(metadata["recycled_ranges"], [[200, 224]])
        fresh = Project.create(self.source, self.directory / "fresh")
        self.assertEqual(fresh.rom.free_ranges, [])
        fresh.apply_patch(output)
        self.assertEqual(fresh.rom.data, expected)
        self.assertEqual(fresh.rom.recycled_ranges, [(200, 224)])
        self.assertEqual(fresh.rom.allocations, [(200, 210)])
        fresh.rom.undo()
        self.assertEqual(fresh.rom.data, fresh.rom.source)
        self.assertEqual(fresh.rom.recycled_ranges, [])
        fresh.rom.redo()
        self.assertEqual(fresh.rom.data, expected)
        fresh.save()
        self.assertEqual(Project.open(fresh.directory).rom.data, expected)

    def test_recycled_patch_failure_rolls_back_bytes_and_pools(self):
        p = self.project
        recovery = self.install_recovery()
        with p.rom.transaction("recycle and allocate"):
            recovery.activate()
            p.rom.write(p.rom.allocate(4), b"data")
        output = p.create_patch(self.directory / "recycled.bps")
        p.rom.undo()
        with patch.object(p.adapter, "validate", return_value=[{"severity": "error", "message": "fixture rejection"}]):
            with self.assertRaisesRegex(RomError, "validation"):
                p.apply_patch(output)
        self.assertEqual(p.rom.data, p.rom.source)
        self.assertEqual(p.rom.recycled_ranges, [])
        self.assertEqual(p.rom.allocations, [])
        self.assertEqual(p.rom.history, [])

    def test_recycled_metadata_cannot_retire_uncleared_data(self):
        p = self.project
        self.install_recovery().authorize_owned()
        p.rom.write(200, b"still in use")
        p.save()
        path = p.directory / "project.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["history"][0]["recycled_after"] = [[200, 224]]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(RomError, "Unallocated recycled"):
            Project.open(p.directory)

    def test_automatic_recovery_only_without_existing_approved_space(self):
        p = self.project
        recovery = self.install_recovery()
        with p.rom.transaction("prepare first addition"):
            p._prepare_addition_space()
            p._prepare_addition_space()
        self.assertEqual(recovery.authorizations, 1)
        p.rom.undo()
        p.approve_free(256, 280, "synthetic user-owned arena")
        p._prepare_addition_space()
        self.assertEqual(recovery.authorizations, 1)
        self.assertEqual(p.rom.recycled_ranges, [])


if __name__ == "__main__":
    unittest.main()
