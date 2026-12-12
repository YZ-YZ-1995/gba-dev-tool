"""Native added-ability identities and a reversible legacy-record migration."""

import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity
from gba_tool.ability_addition import HOOK, earth_eater_stub, record_ability_stub
from gba_tool.project import Project
from gba_tool.rom import GBA_BASE, RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn
import test_ability_addition as legacy_tests
import test_native_gen9_moves as existing


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class AddedAbilityRecordMigrationTests(unittest.TestCase):
    def test_generated_versions_differ_only_at_the_reviewed_condition_byte(self):
        old, new = record_ability_stub(legacy_342_only=True), record_ability_stub()
        self.assertEqual(len(old), len(new))
        self.assertEqual([i for i, (a, b) in enumerate(zip(old, new)) if a != b], [11])
        self.assertEqual((old[11], new[11]), (0xD0, 0xD2))

    def project(self, directory):
        project = Project.create(verified_rom_path(), directory)
        project.approve_free(0x1F80000, 0x2000000,
                             "TEST-ONLY ability width fixture; FF bytes do not authorize production space")
        capacity.apply(project, {"abilities": 46})
        return project

    def legacy(self, project):
        manager = project.ability_addition
        code = struct.unpack_from("<I", project.rom.read(HOOK + 4, 4))[0] - GBA_BASE - 1
        at = code + len(earth_eater_stub(manager.active_absorb_type))
        with project.rom.transaction("TEST-ONLY recreate prior compatible record hook"):
            project.rom.write(at, record_ability_stub(legacy_342_only=True))
        return at

    def test_legacy_reopen_upgrade_changes_one_condition_byte_and_is_recoverable(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            at = self.legacy(project)
            self.assertEqual(project.ability_addition.validate(), [])
            self.assertEqual(project.ability_addition.record_width, "legacy_342_only")
            project.save()
            reopened = Project.open(directory)
            before, allocations = reopened.rom.data, reopened.rom.allocations.copy()
            self.assertTrue(reopened.ability_addition.upgrade_record_width())
            after = reopened.rom.data
            differences = [i for i, (old, new) in enumerate(zip(before, after)) if old != new]
            self.assertEqual(differences, [at + 11], "Only BEQ -> BCS condition byte changes")
            self.assertEqual(reopened.rom.allocations, allocations)
            self.assertEqual(reopened.ability_addition.record_width, "added_ids_u16")
            reopened.rom.undo()
            self.assertEqual(reopened.rom.data, before)
            self.assertEqual(reopened.ability_addition.record_width, "legacy_342_only")
            reopened.rom.redo()
            self.assertEqual(reopened.rom.data, after)
            reopened.save()
            again = Project.open(directory)
            self.assertEqual(again.ability_addition.record_width, "added_ids_u16")
            self.assertFalse(again.ability_addition.upgrade_record_width())
            self.assertEqual([issue for issue in again.validate() if issue["severity"] == "error"], [])

    def test_failed_migration_rolls_back_and_unknown_code_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            at = self.legacy(project)
            manager = project.ability_addition
            before, history = project.rom.data, project.rom.history.copy()
            with patch.object(manager, "validate", side_effect=[[], [{"message": "late failure"}]]):
                with self.assertRaisesRegex(RomError, "migration failed"):
                    manager.upgrade_record_width()
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.history, history)
            with project.rom.transaction("TEST-ONLY unknown hook corruption"):
                project.rom.write(at, b"\0\0")
            corrupted = project.rom.data
            with self.assertRaises(RomError):
                manager.upgrade_record_width()
            self.assertEqual(project.rom.data, corrupted)


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None,
                     "Optional Unicorn and verified source ROM required")
class NativeAddedAbilityWidthTests(unittest.TestCase):
    run_native = legacy_tests.NativeEarthEaterTests.run_native
    cpu = existing.NativeAquaCutterTests.cpu
    execute = existing.NativeAquaCutterTests.execute
    ability_power = existing.NativeAquaCutterTests.ability_power

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = AddedAbilityRecordMigrationTests().project(directory)
            cls.source, cls.modified = project.rom.source, project.rom.data
            legacy = bytearray(cls.modified)
            code = struct.unpack_from("<I", legacy, HOOK + 4)[0] - GBA_BASE - 1
            at = code + len(earth_eater_stub(project.ability_addition.active_absorb_type))
            legacy[at:at + len(record_ability_stub())] = record_ability_stub(legacy_342_only=True)
            cls.legacy = bytes(legacy)

    def test_every_added_identity_survives_real_record_function_and_case_nine_skip(self):
        current = self.modified
        self.modified = self.legacy
        try:
            old = {ability: self.run_native(ability=ability, footer_case=3)["recorded_ability"]
                   for ability in range(343, 388)}
        finally:
            self.modified = current
        for ability in range(342, 388):
            with self.subTest(ability=ability):
                result = self.run_native(ability=ability, footer_case=3)
                self.assertEqual((result["ability"], result["recorded_ability"]), (ability, ability))
                if ability > 342:
                    self.assertEqual(old[ability], ability & 255)
                self.assertEqual(self.run_native(ability=ability, footer_case=9)["recorded_ability"], 0)
        # Old supported IDs keep their exact existing record behavior.
        for ability in (0, 86, 87, 125, 255, 256, 274, 341):
            with self.subTest(old=ability):
                self.assertEqual(self.run_native(ability=ability, footer_case=3),
                                 self.run_native(ability=ability, footer_case=3, original=True))

    def test_record_repair_does_not_select_low_byte_absorb_or_power_effects(self):
        for ability in range(343, 388):
            with self.subTest(ability=ability):
                result = self.run_native(ability=ability, move_type=11)
                self.assertEqual((result["effect"], result["damage"], result["script"]), (0, 0, 0))
        self.assertNotEqual(self.run_native(ability=87, move_type=11)["effect"], 0)
        self.assertEqual(self.ability_power(418, ability=345), 70)
        self.assertGreater(self.ability_power(418, ability=89), 70)
        self.assertEqual(self.ability_power(491, ability=381), 70)
        self.assertGreater(self.ability_power(491, ability=125), 70)
        # Actual attackcanceler/damage VM calls the complete native dispatch.
        for ability in (343, 345, 381, 387):
            self.assertLess(run_damage_script(self.modified, 55, defender_ability=ability)["hp"][1], 200)
        self.assertEqual(run_damage_script(self.modified, 55, defender_ability=87)["hp"], [200, 200])
