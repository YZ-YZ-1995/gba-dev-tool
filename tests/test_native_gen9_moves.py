"""Actual UE55 accuracy/critical execution for an imported Flower Trick ID."""

import copy
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, gen9
from gba_tool import native_gen9_moves as module
from gba_tool.project import Project
from gba_tool.rom import GBA_BASE, RomError
from gba_tool.rom_profiles import verified_rom_path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "artifacts" / "research_lib"))
try:
    import unicorn
    from unicorn import arm_const as ac
except ImportError:
    unicorn = None


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class FlowerTrickImportTests(unittest.TestCase):
    def project(self, directory):
        project = Project.create(verified_rom_path(), directory)
        project.approve_free(0x1F80000, 0x2000000,
                             "TEST-ONLY fixture; FF bytes do not authorize production space")
        return project

    def test_plan_separates_actual_mechanisms_from_other_numeric_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            report = gen9.plan(project, {"moves": ["flower_trick", "axe_kick"]})
            flower, other = report["entries"]
            self.assertEqual(flower["effect_template"], 185)
            self.assertEqual(flower["native_effects"], ["bypass_normal_accuracy_calculation", "guaranteed_critical_hit"])
            self.assertEqual(flower["fields"]["flags"], 0x32)
            self.assertTrue(flower["native_execution_verified"])
            self.assertFalse(flower["full_battle_verified"])
            self.assertEqual((other["effect_template"], other["effect_status"]), (1, "numeric_only"))
            self.assertFalse(other["native_execution_verified"])
            self.assertEqual(project.rom.data, project.rom.source)

    def test_changed_reference_values_never_claim_the_audited_mapping(self):
        pack = gen9.load_pack()
        row = next(row for row in pack["moves"] if row["key"] == module.KEY)
        self.assertIsNotNone(module.specification(row))
        for key, value in [("fields", {**row["fields"], "accuracy": 100}),
                           ("target", "TARGET_BOTH"), ("conditional", {"weather": "rain"})]:
            changed = copy.deepcopy(row)
            changed[key] = value
            self.assertIsNone(module.specification(changed))

    def test_import_first_and_later_id_reopens_and_restores_in_one_undo(self):
        for selection, move in [(["flower_trick"], 938), (["axe_kick", "flower_trick"], 939)]:
            with self.subTest(move=move), tempfile.TemporaryDirectory() as directory:
                project = self.project(directory)
                before = project.rom.data
                old_critical = project.native_move_traits.layout["critical"]["members"]
                report = gen9.apply(project, {"moves": selection})
                self.assertTrue(module.verify(project, move)["ok"])
                self.assertEqual(project.native_move_traits.layout["critical"]["members"], old_critical + [move])
                self.assertEqual([row for row in project.validate() if row["severity"] == "error"], [])
                self.assertEqual(gen9.verify(project, report)["status"], "pass")
                after = project.rom.data
                self.assertEqual(len(project.rom.history), 1)
                project.save()
                reopened = Project.open(directory)
                self.assertTrue(module.verify(reopened, move)["ok"])
                self.assertEqual([row for row in reopened.validate() if row["severity"] == "error"], [])
                reopened.rom.undo()
                self.assertEqual(reopened.rom.data, before)
                reopened.rom.redo()
                self.assertEqual(reopened.rom.data, after)

    def test_import_failure_after_trait_write_rolls_back_capacity_and_every_byte(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            before = project.rom.data
            allocations = project.rom.allocations.copy()
            with patch.object(project.adapter, "update_record", side_effect=RomError("late failure")):
                with self.assertRaisesRegex(RomError, "late failure"):
                    gen9.apply(project, {"moves": ["flower_trick"]})
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            self.assertFalse(project.native_move_traits.active)
            self.assertEqual(project.rom.history, [])

    def test_installer_rejects_old_ids_unallocated_ids_and_changed_numeric_values(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            for ident in (185, 938, True):
                with self.subTest(ident=ident), self.assertRaises(RomError):
                    module.install(project, ident, {"name": "千变万花"})
            capacity.apply(project, {"moves": 1})
            before = project.rom.data
            with self.assertRaisesRegex(RomError, "pinned numeric"):
                module.install(project, 938, {"name": "千变万花", "flags": 0x33})
            self.assertEqual(project.rom.data, before)
            with self.assertRaisesRegex(RomError, "another move ID"):
                module.install(project, 938, {"name": project.adapter.get_record("moves", 1)["name"]})
            self.assertEqual(project.rom.data, before)
            project.adapter.update_record("moves", 938, {"name": "已占用"})
            occupied = project.rom.data
            with self.assertRaisesRegex(RomError, "occupied"):
                module.install(project, 938, {"name": "千变万花"})
            self.assertEqual(project.rom.data, occupied)


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None,
                     "Optional Unicorn and verified source ROM required")
class NativeFlowerTrickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY native move execution fixture")
            cls.source = project.rom.source
            gen9.apply(project, {"moves": ["axe_kick", "flower_trick"]})
            cls.modified = project.rom.data
            cls.criticals = project.native_move_traits.original["critical"]
            cls.move = 939

    def cpu(self, original=False):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(GBA_BASE, 0x2000000)
        cpu.mem_write(GBA_BASE, self.source if original else self.modified)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        def write(at, value, fmt="<I"):
            cpu.mem_write(at, struct.pack(fmt, value))
        write(0x02024218, 0x02030000)
        write(0x020244A8, 0x02031000)
        write(0x0202449C, 0x02034000)
        write(0x02031018, 0x02032000)
        write(0x03005D8C, 0x02033000)  # Native variable getter used by ordinary critical checks.
        write(0x0202406C, 2, "<B")
        write(0x02024077, 1, "<B")  # Native battler-position table: target on side 1.
        write(0x02024084 + 40, 100, "<H")
        write(0x02024084 + 88 + 40, 100, "<H")
        write(0x0202420B, 0, "<B")
        write(0x0202420C, 1, "<B")
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
        cpu.reg_write(ac.UC_ARM_REG_LR, 0x03007FF1)
        return cpu, write

    def execute(self, cpu, start):
        reached = []
        def stop(uc, address, size, context):
            if address == 0x03007FF0:
                reached.append(address)
                uc.emu_stop()
        cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
        cpu.emu_start(GBA_BASE + start + 1, 0, count=20000)
        self.assertEqual(reached, [0x03007FF0], "Complete real native function must return")

    def critical(self, move, ability=0, seed=0, lucky_chant=False,
                 attacker_ability=0, original=False, random_draw=None):
        cpu, write = self.cpu(original)
        write(0x0203F002, ability, "<H")
        write(0x0203F000, attacker_ability, "<H")
        write(0x03005D80, seed)
        if random_draw is not None:
            write(0x0203F03E, random_draw, "<H")
        if lucky_chant:
            write(0x02030000 + 0xC0 + 9 + 3, 4, "<B")
        for reg, val in [(ac.UC_ARM_REG_R0, 0), (ac.UC_ARM_REG_R1, 1),
                         (ac.UC_ARM_REG_R2, move), (ac.UC_ARM_REG_R3, int(random_draw is not None))]:
            cpu.reg_write(reg, val)
        self.execute(cpu, 0x1D5DBE0)
        return cpu.mem_read(0x02024211, 1)[0]

    def accuracy_bypass(self, move, original=False):
        cpu, write = self.cpu(original)
        cpu.reg_write(ac.UC_ARM_REG_R0, move)
        cpu.reg_write(ac.UC_ARM_REG_R1, 0)
        self.execute(cpu, 0x1D4881C)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def protect(self, move, protected):
        cpu, write = self.cpu()
        write(0x020241EA, move, "<H")
        write(0x0202433C + 16, int(protected), "<B")
        cpu.reg_write(ac.UC_ARM_REG_R0, move)
        cpu.reg_write(ac.UC_ARM_REG_R1, 0)
        self.execute(cpu, 0x1D48628)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_complete_critical_routine_honors_new_id_and_existing_armor_rules(self):
        for seed in (0, 1, 42, 0xFFFFFFFF):
            self.assertEqual(self.critical(self.move, seed=seed), 2)
        self.assertEqual(self.critical(1), 1)
        self.assertEqual(self.critical(938), 1, "Numerical-only adjacent new move must not get this effect")
        for ability in (4, 260):  # Actual UE55 Battle Armor / Shell Armor IDs.
            self.assertEqual(self.critical(self.move, ability=ability), 1)
        self.assertEqual(self.critical(self.move, lucky_chant=True), 1)
        self.assertEqual(self.critical(self.move, ability=4, attacker_ability=104), 2)

    def test_complete_accuracy_precheck_uses_new_row_and_preserves_existing_moves(self):
        self.assertEqual(self.accuracy_bypass(self.move), 1)
        self.assertEqual(self.accuracy_bypass(938), 0)
        for move in (1, 33, 185, 332, 524):
            self.assertEqual(self.accuracy_bypass(move), self.accuracy_bypass(move, original=True))
        self.assertEqual(self.accuracy_bypass(1), 0)
        self.assertEqual(self.accuracy_bypass(185), 1)

    def test_all_old_guaranteed_criticals_retain_native_outcomes(self):
        for move in self.criticals:
            for ability in (0, 4, 260):
                with self.subTest(move=move, ability=ability):
                    self.assertEqual(self.critical(move, ability=ability),
                                     self.critical(move, ability=ability, original=True))

    def test_complete_native_protect_check_still_blocks_accuracy_zero_move(self):
        for move in (1, 185, self.move):
            with self.subTest(move=move):
                self.assertEqual(self.protect(move, False), 0)
                self.assertEqual(self.protect(move, True), 1)


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class AquaCutterImportTests(unittest.TestCase):
    project = FlowerTrickImportTests.project

    def test_pinned_source_uses_increased_stage_and_slicing_not_always_critical(self):
        path = ROOT / "references/scarlet-violet/src_data_moves_info.h"
        raw = path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_AQUA_CUTTER]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        self.assertIn(".criticalHitStage = B_UPDATED_MOVE_DATA >= GEN_3 ? 1 : 2", definition)
        self.assertIn(".slicingMove = TRUE", definition)
        self.assertNotIn(".alwaysCriticalHit", definition)
        row = next(row for row in gen9.load_pack()["moves"] if row["key"] == module.AQUA_KEY)
        self.assertIsNotNone(module.specification(row))
        changed = copy.deepcopy(row)
        changed["fields"]["accuracy"] = 0
        self.assertIsNone(module.specification(changed))

    def test_plan_reports_native_high_critical_and_sharpness_without_guarantee(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            row = gen9.plan(project, {"moves": ["aqua_cutter"]})["entries"][0]
            self.assertEqual(row["target_id"], 938)
            self.assertNotEqual(row["target_id"], 895, "Upstream enum is never a ROM ID")
            self.assertEqual(row["effect_template"], 163)
            self.assertEqual(row["fields"], {**module.AQUA_FIELDS, "name": "水波刀"})
            self.assertEqual(row["native_effects"], ["increased_critical_hit_stage", "sharpness_slicing_bonus"])
            self.assertFalse(row["full_battle_verified"])

    def test_first_and_later_id_preserve_source_rows_reopen_and_undo(self):
        cases = [(["aqua_cutter"], 938, "水波刀"),
                 (["axe_kick", {"key": "aqua_cutter", "name": "水刃测试"}], 939, "水刃测试")]
        for selection, move, name in cases:
            with self.subTest(move=move), tempfile.TemporaryDirectory() as directory:
                project = self.project(directory)
                before = project.rom.data
                old = project.native_move_traits.layout
                report = gen9.apply(project, {"moves": selection})
                self.assertEqual(project.adapter.get_record("moves", move)["name"], name)
                result = module.verify(project, move, module.AQUA_KEY)
                self.assertTrue(result["ok"])
                self.assertTrue(result["native_slicing_list"])
                self.assertFalse(result["native_critical_list"])
                self.assertEqual(project.native_move_traits.layout["critical"], old["critical"])
                self.assertEqual(project.native_move_traits.layout["slicing"]["members"],
                                 old["slicing"]["members"] + [move])
                self.assertEqual(project.rom.read(project.move_addition.offset("stats"), 938 * 12),
                                 before[module.STATS:module.STATS + 938 * 12])
                self.assertEqual(project.rom.read(module.ANIMATIONS, 938 * 4),
                                 before[module.ANIMATIONS:module.ANIMATIONS + 938 * 4])
                self.assertEqual(gen9.verify(project, report)["status"], "pass")
                existing = gen9.plan(project, {"moves": [{"key": "aqua_cutter", "name": name}]})["entries"][0]
                self.assertEqual(existing["action"], "exists")
                self.assertEqual(existing["effect_mapping"], module.AQUA_KEY)
                self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
                after = project.rom.data
                project.save()
                reopened = Project.open(directory)
                self.assertTrue(module.verify(reopened, move, module.AQUA_KEY)["ok"])
                reopened.rom.undo()
                self.assertEqual(reopened.rom.data, before)
                reopened.rom.redo()
                self.assertEqual(reopened.rom.data, after)

    def test_late_failure_rolls_back_slicing_capacity_and_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            before = project.rom.data
            with patch.object(project.adapter, "update_record", side_effect=RomError("late slicing failure")):
                with self.assertRaisesRegex(RomError, "late slicing failure"):
                    gen9.apply(project, {"moves": ["aqua_cutter"]})
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, [])
            self.assertEqual(project.rom.history, [])
            self.assertFalse(project.native_move_traits.active)

    def test_guaranteed_critical_or_wrong_flags_cannot_be_installed_as_aqua_cutter(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            capacity.apply(project, {"moves": 1})
            with self.assertRaisesRegex(RomError, "pinned numeric"):
                module.install(project, 938, {"name": "水波刀", "flags": 0x32}, module.AQUA_KEY)
            project.native_move_traits.extend({"critical": [938]})
            before = project.rom.data
            with self.assertRaisesRegex(RomError, "guaranteed-critical"):
                module.install(project, 938, {"name": "水波刀"}, module.AQUA_KEY)
            self.assertEqual(project.rom.data, before)

    def test_existing_name_does_not_claim_an_uninstalled_mechanism(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            capacity.apply(project, {"moves": 1})
            numerical = {**module.AQUA_FIELDS, "name": "水波刀", "flags": 0x33}
            project.adapter.update_record("moves", 938, numerical)
            before = project.rom.data
            row = gen9.plan(project, {"moves": ["aqua_cutter"]})["entries"][0]
            self.assertEqual((row["action"], row["target_id"]), ("exists", 938))
            self.assertEqual(row["effect_status"], "existing_mechanism_unverified")
            self.assertFalse(row["native_execution_verified"])
            self.assertNotIn("effect_mapping", row)
            self.assertEqual(project.rom.data, before)
            project.rom.undo()  # Remove only the deliberately inert numerical edit.
            module.install(project, 938, {"name": "水波刀"}, module.AQUA_KEY)
            existing = gen9.plan(project, {"moves": ["aqua_cutter"]})["entries"][0]
            self.assertEqual((existing["action"], existing["target_id"]), ("exists", 938))
            self.assertEqual(existing["effect_mapping"], module.AQUA_KEY)
            self.assertTrue(existing["native_execution_verified"])


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None,
                     "Optional Unicorn and verified source ROM required")
class NativeAquaCutterTests(unittest.TestCase):
    cpu = NativeFlowerTrickTests.cpu
    execute = NativeFlowerTrickTests.execute
    critical = NativeFlowerTrickTests.critical
    accuracy_bypass = NativeFlowerTrickTests.accuracy_bypass
    protect = NativeFlowerTrickTests.protect

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY native Aqua Cutter execution fixture")
            cls.source = project.rom.source
            gen9.apply(project, {"moves": ["axe_kick", "aqua_cutter", "flower_trick"]})
            cls.modified = project.rom.data
            cls.slicing = project.native_move_traits.original["slicing"]
            cls.move, cls.flower, cls.numeric = 939, 940, 938

    def ability_power(self, move, ability=79, power=70, suppressed=False, original=False):
        cpu, write = self.cpu(original)
        write(0x0203F000, ability, "<H")
        write(0x03007D00, power)
        if suppressed:
            write(0x02030002, 0x40, "<B")
        for reg, val in [(ac.UC_ARM_REG_R0, move), (ac.UC_ARM_REG_R1, 11),
                         (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)]:
            cpu.reg_write(reg, val)
        self.execute(cpu, 0x1D5F09C)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_complete_critical_function_uses_stage_one_threshold_not_guarantee(self):
        for draw in (0, 2729, 2730, 8191, 8192, 32767, 32768, 65535):
            with self.subTest(draw=draw):
                expected = 2 if draw < 8192 else 1
                self.assertEqual(self.critical(self.move, random_draw=draw), expected)
                self.assertEqual(self.critical(163, original=True, random_draw=draw), expected)
        self.assertEqual(self.critical(1, random_draw=2730), 1)
        self.assertEqual(self.critical(self.move, random_draw=2730), 2)
        self.assertEqual(self.critical(self.move, random_draw=8192), 1)
        self.assertEqual(self.critical(self.flower, random_draw=8192), 2)
        for ability in (4, 260):
            self.assertEqual(self.critical(self.move, ability=ability, random_draw=0), 1)
        self.assertEqual(self.critical(self.move, random_draw=0, lucky_chant=True), 1)
        self.assertEqual(self.critical(self.move, ability=4, attacker_ability=104, random_draw=0), 2)

    def test_complete_native_sharpness_path_boosts_new_id_and_respects_suppression(self):
        self.assertEqual(self.ability_power(self.move), 105)
        self.assertEqual(self.ability_power(self.move, ability=0), 70)
        self.assertEqual(self.ability_power(self.move, ability=89), 70, "Aqua Cutter is not a punching move")
        self.assertEqual(self.ability_power(self.move, ability=181), 70, "Non-contact Aqua Cutter gets no Tough Claws bonus")
        self.assertGreater(self.ability_power(163, ability=181, original=True), 70)
        self.assertEqual(self.ability_power(self.move, suppressed=True), 70)
        self.assertEqual(self.ability_power(self.numeric), 70)
        self.assertEqual(self.ability_power(self.flower), 70)
        self.assertEqual(self.ability_power(self.move, power=80), 120)

    def test_every_original_slicing_move_retains_complete_native_power_results(self):
        for move in self.slicing:
            for ability in (0, 79):
                with self.subTest(move=move, ability=ability):
                    self.assertEqual(self.ability_power(move, ability=ability),
                                     self.ability_power(move, ability=ability, original=True))

    def test_aqua_cutter_keeps_normal_accuracy_and_protect_checks(self):
        self.assertEqual(self.accuracy_bypass(self.move), 0)
        self.assertEqual(self.protect(self.move, False), 0)
        self.assertEqual(self.protect(self.move, True), 1)
