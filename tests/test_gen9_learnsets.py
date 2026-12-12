"""Move identity, missing-data refusal and native learning-table round trips."""

import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool import gen9_learnsets as learning
from gba_tool.capacity import apply as grow_capacity
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path


HAS_SOURCES = learning.IDENTITIES_PATH.exists() and learning.LEARNSETS_PATH.exists()


@unittest.skipUnless(HAS_SOURCES, "pinned learning sources are unavailable")
class MoveIdentityTests(unittest.TestCase):
    def project(self, rows):
        return SimpleNamespace(adapter=SimpleNamespace(records=lambda table: rows))

    def test_current_rom_names_resolve_ids_without_using_any_external_enum(self):
        project = self.project([{"id": 0, "name": "-"}, {"id": 7, "name": "抓"}])
        report = learning.resolve_moves(project, ["MOVE_SCRATCH"])
        self.assertEqual(report["resolved"], {"MOVE_SCRATCH": 7})
        self.assertEqual(report["translation_commit"], learning.TRANSLATION_COMMIT)

    def test_duplicate_names_require_explicit_id_and_new_ids_are_never_auto_assigned(self):
        project = self.project([{"id": 7, "name": "抓"}, {"id": 8, "name": "抓"},
                                {"id": 950, "name": "起草"}])
        report = learning.resolve_moves(project, ["MOVE_SCRATCH", "MOVE_TRAILBLAZE"])
        self.assertEqual(len(report["refused"]), 2)
        self.assertEqual(report["refused"][0]["candidates"], [7, 8])
        report = learning.resolve_moves(project, ["MOVE_SCRATCH", "MOVE_TRAILBLAZE"],
                                        {"MOVE_SCRATCH": 8, "MOVE_TRAILBLAZE": 950})
        self.assertEqual(report["resolved"], {"MOVE_SCRATCH": 8, "MOVE_TRAILBLAZE": 950})

    def test_outer_whitespace_is_normalized_and_collisions_still_require_explicit_id(self):
        project = self.project([{"id": 7, "name": " 扑击 "}])
        report = learning.resolve_moves(project, ["MOVE_BODY_PRESS"])
        self.assertEqual(report["resolved"], {"MOVE_BODY_PRESS": 7})
        self.assertTrue(report["entries"][0]["outer_whitespace_removed"])
        project = self.project([{"id": 7, "name": "抓"}, {"id": 8, "name": " 抓 "}])
        self.assertEqual(learning.resolve_moves(project, ["MOVE_SCRATCH"])["resolved"], {})
        self.assertEqual(learning.resolve_moves(project, ["MOVE_SCRATCH"],
                                               {"MOVE_SCRATCH": 8})["resolved"], {"MOVE_SCRATCH": 8})
        self.assertEqual(learning.resolve_moves(self.project([{"id": 7, "name": "扑 击"}]),
                                               ["MOVE_BODY_PRESS"])["resolved"], {})

    def test_pinned_historical_english_join_resolves_legacy_names_without_using_historical_ids(self):
        project = self.project([{"id": 7, "name": "空气斩"}, {"id": 8, "name": "换挡"}])
        report = learning.resolve_moves(project, ["MOVE_AIR_SLASH", "MOVE_SHIFT_GEAR"])
        self.assertEqual(report["resolved"], {"MOVE_AIR_SLASH": 7, "MOVE_SHIFT_GEAR": 8})
        self.assertTrue(all(row["name_match"] == "historical" for row in report["entries"]))
        self.assertEqual(report["historical_translation_commit"], learning.LEGACY_COMMIT)

    def test_audited_petal_dance_requires_the_callers_explicit_native_selection(self):
        path = learning.ROOT / "artifacts/ue56-learnset-explicit-native-moves.json"
        data = json.loads(path.read_bytes())
        from gba_tool.rom_profiles import VERIFIED_SHA256
        self.assertEqual(data["source_rom_sha256"], VERIFIED_SHA256)
        project = self.project([{"id": 80, "name": "花瓣舞"}, {"id": 937, "name": " 花瓣舞"}])
        automatic = learning.resolve_moves(project, ["MOVE_PETAL_DANCE"])
        self.assertEqual(automatic["resolved"], {})
        self.assertEqual(automatic["refused"][0]["candidates"], [80, 937])
        selected = learning.resolve_moves(project, ["MOVE_PETAL_DANCE"], data["actual_moves"])
        self.assertEqual(selected["resolved"], {"MOVE_PETAL_DANCE": 80})

    def test_petal_dance_mapping_evidence_matches_recorded_digest(self):
        path = learning.ROOT / "artifacts/ue56-learnset-explicit-native-moves.json"
        data = json.loads(path.read_bytes())
        evidence = learning.ROOT / data["evidence"]["path"]
        if not evidence.is_file():
            self.skipTest(f"Audit evidence is not kept on this machine: {evidence}")
        self.assertEqual(hashlib.sha256(evidence.read_bytes()).hexdigest(), data["evidence"]["sha256"])

    def test_wrong_missing_or_unallocated_identity_is_refused_without_guessing_aliases(self):
        project = self.project([{"id": 7, "name": "空气切割"}, {"id": 950, "name": "占位招式"}])
        for explicit in (None, {"MOVE_AIR_SLASH": 7}, {"MOVE_AIR_SLASH": 951},
                         {"MOVE_AIR_SLASH": True}):
            report = learning.resolve_moves(project, ["MOVE_AIR_SLASH"], explicit)
            self.assertEqual(report["resolved"], {})
            self.assertEqual(len(report["refused"]), 1)

    def test_changed_derived_reference_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "identities.json"
            path.write_bytes(learning.IDENTITIES_PATH.read_bytes() + b"\n")
            with patch.object(learning, "IDENTITIES_PATH", path):
                with self.assertRaisesRegex(RomError, "SHA-256"):
                    learning.resolve_moves(self.project([]), ["MOVE_SCRATCH"])


@unittest.skipUnless(HAS_SOURCES and verified_rom_path(), "verified ROM or learning data are unavailable")
class LearningImportTests(unittest.TestCase):
    def test_complete_batch_native_egg_readback_rollback_and_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY learning arena; FF bytes do not prove gameplay safety")
            grow_capacity(project, {"species": 2, "moves": 3})
            identities, source_species = learning._references()
            available = [row["id"] for row in project.adapter.records("moves") if row["id"] >= 938]
            actual = {}
            for symbol, target in zip(("MOVE_GRASSY_GLIDE", "MOVE_TERA_BLAST", "MOVE_TRAILBLAZE"), available):
                project.adapter.update_record("moves", target, {"name": identities[symbol]["names_zh"][0]})
                actual[symbol] = target
            targets = [row["id"] for row in project.adapter.records("species") if row["id"] >= 1200]
            species = dict(zip(("SPECIES_SPRIGATITO", "SPECIES_FLORAGATO"), targets))
            scratch = learning.resolve_moves(project, ["MOVE_SCRATCH"])["resolved"]["MOVE_SCRATCH"]
            project.adapter.update_record("tm_moves", 0, {"move": scratch})
            tutor_at = project.adapter.species_offset("tutor") + targets[0] * 16
            with project.rom.transaction("Preserve user's unused tutor high bit"):
                old = int.from_bytes(project.rom.read(tutor_at, 16), "little")
                project.rom.write(tutor_at, (old | (1 << 127)).to_bytes(16, "little"))
            before = project.rom.data
            allocations = project.rom.allocations.copy()
            history = len(project.rom.history)
            refusal = learning.plan_learnsets(project, species)
            self.assertEqual(len(refusal["refused"]), 2)
            self.assertTrue(all(row["missing_moves"] for row in refusal["refused"]))
            with self.assertRaisesRegex(RomError, "without writes"):
                learning.import_learnsets(project, species)
            self.assertEqual(project.rom.data, before)
            update = project.adapter.update_record

            def fail_second_species(kind, target, fields):
                if kind == "level_up" and target == targets[1]:
                    raise RomError("injected second-species learning failure")
                return update(kind, target, fields)

            with project.rom.transaction("Outer operation catches failed learning batch"):
                with patch.object(project.adapter, "update_record", side_effect=fail_second_species):
                    with self.assertRaisesRegex(RomError, "second-species"):
                        learning.import_learnsets(project, species, actual)
                self.assertEqual(project.rom.data, before)
                self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(len(project.rom.history), history)
            report = learning.import_learnsets(project, species, actual)
            self.assertTrue(report["applied"])
            self.assertTrue(any(row["unrepresented_teachable"] for row in report["ready"]))
            for row in report["ready"]:
                target = row["target_id"]
                self.assertFalse(project.adapter.get_record("tm", target)["compatible"][0])
                for kind, fields in row["fields"].items():
                    self.assertEqual({key: project.adapter.get_record(kind, target)[key] for key in fields}, fields)
                self.assertEqual(project.adapter.get_record("level_up", target)["moves"][0]["level"], 1)
                self.assertEqual(len(row["fields"]["egg"]["moves"]),
                                 len(source_species[row["source_symbol"]]["sv"]["EggMoves"]))
            self.assertTrue(int.from_bytes(project.rom.read(tutor_at, 16), "little") & (1 << 127))
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
            installed = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, installed)
            self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
            # Verify numeric native ranges separately from SV breeding eligibility.
            mechanical_egg = [actual["MOVE_TERA_BLAST"], scratch]
            self.assertGreaterEqual(mechanical_egg[0], 939)
            project.adapter.update_record("egg", targets[1], {"moves": mechanical_egg})
            self.check_native_egg_reader(project, targets[1], mechanical_egg)
            project.rom.undo()
            self.assertEqual(project.rom.data, installed)
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            # Full import also verifies the real logical payload when the native
            # reader keeps original species in place and scans a bounded new segment.
            original_eggs = project.adapter._egg_lists()
            original_at, original_words = project.adapter.egg_offset, project.adapter.egg_word_count
            original_bytes = project.rom.read(original_at, original_words * 2)
            words = 1 + sum(1 + len(source_species[symbol]["sv"]["EggMoves"])
                            for symbol in species if source_species[symbol]["sv"]["EggMoves"])
            project.egg_expansion.install_split(words)
            split = project.egg_expansion.split_layout()
            split_report = learning.import_learnsets(project, species, actual)
            self.assertTrue(split_report["applied"])
            self.assertEqual(project.rom.read(original_at, original_words * 2), original_bytes)
            self.assertEqual({key: value for key, value in project.adapter._egg_lists().items() if key < 1200},
                             original_eggs)
            expected = learning._egg_payload(project.adapter._egg_lists())
            self.assertEqual(len(expected) // 2, split_report["egg_table_words"])
            for row in split_report["ready"]:
                self.check_native_egg_reader(project, row["target_id"], row["fields"]["egg"]["moves"])
            old_species, old_moves = next(iter(original_eggs.items()))
            self.check_native_egg_reader(project, old_species, old_moves)
            installed_split = project.rom.data
            project.save()
            split_reopened = Project.open(project.directory)
            self.assertEqual(split_reopened.rom.data, installed_split)
            self.assertEqual(split_reopened.egg_expansion.split_layout(), split)
            self.assertEqual(learning._egg_payload(split_reopened.adapter._egg_lists()), expected)
            self.assertEqual([issue for issue in split_reopened.validate() if issue["severity"] == "error"], [])

    def test_level_teaching_import_preserves_existing_egg_bytes_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY learning arena; FF bytes do not prove gameplay safety")
            grow_capacity(project, {"species": 2, "moves": 3})
            identities, _ = learning._references()
            actual = {}
            for symbol, target in zip(("MOVE_GRASSY_GLIDE", "MOVE_TERA_BLAST", "MOVE_TRAILBLAZE"), range(938, 941)):
                project.adapter.update_record("moves", target, {"name": identities[symbol]["names_zh"][0]})
                actual[symbol] = target
            species = {"SPECIES_SPRIGATITO": 1200, "SPECIES_FLORAGATO": 1201}
            scratch = learning.resolve_moves(project, ["MOVE_SCRATCH"])["resolved"]["MOVE_SCRATCH"]
            project.adapter.update_record("egg", 1200, {"moves": [scratch]})
            egg_before = learning._egg_state(project)
            before, allocations, recycled = project.rom.data, project.rom.allocations.copy(), project.rom.recycled_ranges.copy()
            history = len(project.rom.history)
            update = project.adapter.update_record

            def fail_last_teaching(kind, target, fields):
                if kind == "tutor" and target == 1201:
                    raise RomError("injected last teaching write failure")
                return update(kind, target, fields)

            with patch.object(project.adapter, "update_record", side_effect=fail_last_teaching):
                with self.assertRaisesRegex(RomError, "last teaching"):
                    learning.import_level_teaching(project, species, actual)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(project.rom.recycled_ranges, recycled)
            self.assertEqual(len(project.rom.history), history)
            report = learning.import_level_teaching(project, species, actual)
            self.assertEqual(report["applied_tables"], ["level_up", "tm", "tutor"])
            self.assertFalse(report["egg_imported"])
            self.assertEqual(len(report["pending_egg_species"]), 2)
            self.assertTrue(report["existing_egg_state_byte_identical"])
            self.assertEqual(learning._egg_state(project), egg_before)
            for row in report["ready"]:
                for kind in ("level_up", "tm", "tutor"):
                    values = project.adapter.get_record(kind, row["target_id"])
                    self.assertEqual({key: values[key] for key in row["fields"][kind]}, row["fields"][kind])
            installed = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, installed)
            self.assertEqual(learning._egg_state(reopened), egg_before)
            self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)

    def check_native_egg_reader(self, project, species, expected):
        research = learning.ROOT / "artifacts/research_lib"
        if not (research / "unicorn").exists():
            return
        sys.path.insert(0, str(research))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
            from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                                            UC_ARM_REG_R1, UC_ARM_REG_SP)
        finally:
            sys.path.remove(str(research))
        emulator = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        emulator.mem_map(0x08000000, 0x2000000)
        emulator.mem_write(0x08000000, project.rom.data)
        emulator.mem_map(0x02000000, 0x40000)
        emulator.mem_map(0x03000000, 0x8000)
        emulator.reg_write(UC_ARM_REG_SP, 0x03007F00)
        emulator.reg_write(UC_ARM_REG_LR, 0x03000001)
        emulator.reg_write(UC_ARM_REG_R0, 0x02000000)
        emulator.reg_write(UC_ARM_REG_R1, 0x02001000)

        def code(uc, address, size, user_data):
            if address == 0x03000000:
                uc.emu_stop()
            elif address == 0x0806A518:
                self.assertEqual(uc.reg_read(UC_ARM_REG_R1), 11)
                uc.reg_write(UC_ARM_REG_R0, species)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        emulator.hook_add(UC_HOOK_CODE, code)
        emulator.emu_start(0x080703C9, 0, count=100000)
        self.assertEqual(emulator.reg_read(UC_ARM_REG_R0), len(expected))
        self.assertEqual(list(struct.unpack(f"<{len(expected)}H", emulator.mem_read(0x02001000, len(expected) * 2))), expected)


if __name__ == "__main__":
    unittest.main()
