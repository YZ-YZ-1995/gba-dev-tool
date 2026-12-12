"""Actual applied-report binding, atomic import and persistent evolution edits."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import assembled_evolutions as workflow, gen9
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path


@unittest.skipUnless(verified_rom_path() and workflow.native.PROVENANCE_PATH.exists(),
                     "verified ROM and pinned evolution evidence unavailable")
class AssembledEvolutionTests(unittest.TestCase):
    def test_real_import_report_readonly_apply_rollback_undo_and_reopen(self):
        with tempfile.TemporaryDirectory(prefix="gba-assembled-evolutions-") as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "copy")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY evolution workflow arena; not production ownership evidence")
            keys = ["sprigatito", "floragato", "capsakid", "scovillain", "tadbulb", "bellibolt",
                    "cetoddle", "cetitan", "dipplin", "hydrapple", "greavard", "houndstone",
                    "lechonk", "oinkologne", "finizen", "palafin"]
            pack = gen9.load_pack()
            slugs = {slug for row in pack["species"] if row["key"] in keys
                     for slug in row["ability_slugs"]}
            # Include the independently reserved native342 identity before any
            # other new ability. No external enum is used as a ROM ID.
            abilities = ["earth_eater"] + [row["key"] for row in pack["abilities"]
                                           if row["key"] in slugs and row["key"] != "earth_eater"]
            aliases = gen9.load_aliases(Path(__file__).resolve().parents[1] /
                                        "artifacts" / "ue56-ability-aliases.json")
            report = gen9.apply(project, {"species": keys, "moves": ["tera_blast", "dragon_cheer"],
                                         "abilities": abilities}, aliases=aliases)
            self.assertEqual(gen9.verify(project, report)["status"], "pass")
            original_report = copy.deepcopy(report)
            project.save()
            before, allocations, history = project.rom.data, project.rom.allocations.copy(), len(project.rom.history)
            before_disk = {path.name: path.read_bytes() for path in project.directory.iterdir() if path.is_file()}
            digest = hashlib.sha256(before).hexdigest()
            prepared = workflow.plan(project, report, require_complete=False)
            self.assertTrue(prepared["ok"])
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(len(project.rom.history), history)
            self.assertEqual({path.name: path.read_bytes() for path in project.directory.iterdir() if path.is_file()}, before_disk)
            ready = {row["source_symbol"]: row for row in prepared["ready"]}
            self.assertEqual(ready["SPECIES_SPRIGATITO"]["action"], "already_current")
            self.assertEqual(ready["SPECIES_CAPSAKID"]["fields"]["evolutions"][0]["parameter"], 95)
            dragon_cheer = next(row["target_id"] for row in report["entries"] if row["key"] == "dragon_cheer")
            self.assertEqual(ready["SPECIES_DIPPLIN"]["fields"]["evolutions"][0]["parameter"], dragon_cheer)
            deferred = {row["source_symbol"]: row for row in prepared["deferred"]}
            for symbol in ("SPECIES_GREAVARD", "SPECIES_LECHONK", "SPECIES_FINIZEN"):
                self.assertIn(symbol, deferred)
                self.assertEqual(deferred[symbol]["current_rows"], [])
            self.assertIn("18:00", deferred["SPECIES_GREAVARD"]["reason"])
            with self.assertRaisesRegex(RomError, "all120"):
                workflow.plan(project, report)
            with self.assertRaisesRegex(RomError, "changed since"):
                workflow.apply(project, report, "0" * 64, require_complete=False)

            # A changed supported expression cannot be silently replaced, even
            # when the name/stats in the original report still match.
            capsakid = ready["SPECIES_CAPSAKID"]["target_id"]
            project.adapter.update_record("evolutions", capsakid, {"evolutions": [
                {"method": 4, "qualifier": 0, "parameter": 1, "target": capsakid, "auxiliary": 0}]})
            self.assertFalse(workflow.plan(project, report, require_complete=False)["ok"])
            with self.assertRaisesRegex(RomError, "conflicts"):
                workflow.apply(project, report, hashlib.sha256(project.rom.data).hexdigest(), require_complete=False)
            project.rom.undo()
            self.assertEqual(project.rom.data, before)

            terminal = prepared["actual_species"]["SPECIES_SCOVILLAIN"]
            project.adapter.update_record("evolutions", terminal, {"evolutions": [
                {"method": 4, "qualifier": 0, "parameter": 50, "target": capsakid, "auxiliary": 0}]})
            terminal_plan = workflow.plan(project, report, require_complete=False)
            self.assertFalse(terminal_plan["ok"])
            self.assertTrue(any(row["target_id"] == terminal for row in terminal_plan["conflicts"]))
            project.rom.undo()
            self.assertEqual(project.rom.data, before)

            update = project.adapter.update_record
            tadbulb = ready["SPECIES_TADBULB"]["target_id"]
            def fail_later(kind, target, fields):
                if kind == "evolutions" and target == tadbulb:
                    raise RomError("injected later evolution failure")
                return update(kind, target, fields)
            with patch.object(project.adapter, "update_record", side_effect=fail_later):
                with self.assertRaisesRegex(RomError, "later evolution"):
                    workflow.apply(project, report, digest, require_complete=False)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(len(project.rom.history), history)
            result, revised = workflow.apply(project, report, digest, require_complete=False)
            self.assertTrue(result["applied"])
            self.assertGreaterEqual(result["written_expressions"], 4)
            self.assertEqual(report, original_report)
            self.assertEqual(gen9.verify(project, revised)["status"], "pass")
            after = project.rom.data
            source_at = project.adapter.species_offset("evolutions")
            self.assertEqual(before[source_at:source_at + 1200 * 40], after[source_at:source_at + 1200 * 40])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, after)
            self.assertEqual(gen9.verify(reopened, revised)["status"], "pass")
            current = workflow.plan(reopened, revised, require_complete=False)
            self.assertEqual(current["counts"]["write"], 0)
            self.assertTrue(current["ok"])
            again, _ = workflow.apply(reopened, revised, hashlib.sha256(after).hexdigest(), require_complete=False)
            self.assertEqual(again["written_expressions"], 0)
            self.assertEqual(reopened.rom.data, after)
            from gba_tool import greavard_night
            mapping = {symbol: prepared["actual_species"][symbol]
                       for symbol in ("SPECIES_GREAVARD", "SPECIES_HOUNDSTONE")}
            greavard_night.install(reopened, mapping)
            patched = workflow.plan(reopened, revised, require_complete=False)
            self.assertTrue(patched["ok"])
            self.assertEqual(next(row for row in patched["ready"]
                                  if row["source_symbol"] == "SPECIES_GREAVARD")["action"], "already_current")
            result, updated = workflow.apply(reopened, revised, hashlib.sha256(reopened.rom.data).hexdigest(),
                                             require_complete=False)
            self.assertEqual(result["written_expressions"], 0)
            self.assertEqual(gen9.verify(reopened, updated)["status"], "pass")

    def test_untrusted_report_rejected_before_project_access(self):
        for value in ({}, {"format": "gba-gen9-plan-1", "applied": False},
                      {"format": "gba-gen9-plan-1", "applied": True,
                       "source": {"commit": "0" * 40}, "entries": []}):
            with self.assertRaisesRegex(RomError, "actual applied"):
                workflow.plan(None, value)

    def test_cli_rejects_output_collisions_before_opening_project(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "import_assembled_evolutions.py"
        spec = importlib.util.spec_from_file_location("assembled_evolution_cli", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "copy"
            source.mkdir()
            existing = root / "existing.json"
            existing.write_text("old", encoding="utf8")
            build_report = root / "output.gba.build.json"
            build_report.write_text("old", encoding="utf8")
            common = ["--project", str(source), "--applied-report", str(root / "unused.json"),
                      "--apply", "--expected-working-sha256", "0" * 64]
            cases = [
                ["--output-plan", str(existing), "--in-place", "--updated-report", str(root / "new.json")],
                ["--output-plan", str(root / "same.json"), "--in-place", "--updated-report", str(root / "same.json")],
                ["--output-plan", str(root / "plan.json"), "--in-place", "--updated-report", str(root / "new.json"),
                 "--rom", str(root / "output.gba")],
                ["--output-plan", str(root / "new-copy" / "project.json"),
                 "--output-project", str(root / "new-copy"), "--updated-report", str(root / "new.json")],
            ]
            with patch.object(module.Project, "open") as open_project, patch("sys.stderr"):
                for extra in cases:
                    with self.subTest(extra=extra), self.assertRaises(SystemExit) as caught:
                        module.main(common + extra)
                    self.assertEqual(caught.exception.code, 2)
                open_project.assert_not_called()
            self.assertEqual(existing.read_text(encoding="utf8"), "old")
            self.assertEqual(build_report.read_text(encoding="utf8"), "old")


if __name__ == "__main__":
    unittest.main()
