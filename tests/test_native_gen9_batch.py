"""Actual UE55 scripts for a further batch of bounded Gen 9 mechanisms."""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9
from gba_tool import native_gen9_moves as module
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn
import test_native_gen9_moves as existing_tests

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("lumina_crash", "pounce", "chilling_water", "kowtow_cleave", "hyper_drill", "mighty_cleave")
ALL = ["axe_kick", *KEYS, "trailblaze", "aqua_cutter", "flower_trick"]


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class Gen9BatchImportTests(unittest.TestCase):
    def project(self, directory):
        project = Project.create(verified_rom_path(), directory)
        project.approve_free(0x1F80000, 0x2000000,
                             "TEST-ONLY fixture; FF bytes do not authorize production space")
        return project

    def test_exact_source_secondary_contact_slicing_protect_and_champions_rules(self):
        raw = (ROOT / "references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        expected = {"lumina_crash": (".spDef = 2", ".chance = 100"),
                    "pounce": (".speed = 1", ".chance = 100", ".makesContact = TRUE"),
                    "chilling_water": (".attack = 1", ".chance = 100"),
                    "kowtow_cleave": (".accuracy = 0", ".slicingMove = TRUE", ".makesContact = TRUE"),
                    "hyper_drill": ("B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? 120 : 100", ".ignoresProtect = TRUE"),
                    "mighty_cleave": (".ignoresProtect = TRUE", ".slicingMove = TRUE")}
        pack = gen9.load_pack()
        for key in KEYS:
            with self.subTest(key=key):
                row = next(row for row in pack["moves"] if row["key"] == key)
                begin = text.index("[" + row["source_symbol"] + "]")
                definition = text[begin:text.index("\n    [MOVE_", begin + 1)]
                for fragment in expected[key]:
                    self.assertIn(fragment, definition)
                result = module.specification(row)
                self.assertIsNotNone(result)
                self.assertFalse(result["full_battle_verified"])
                changed = copy.deepcopy(row)
                changed["fields"]["accuracy"] = 90
                self.assertIsNone(module.specification(changed))
                if key in ("pounce", "chilling_water", "hyper_drill"):
                    self.assertIn(".metronomeBanned = TRUE", definition)
                    self.assertTrue(any("挥指" in s for s in result["effect_limitations"]))
                if key in ("lumina_crash", "chilling_water"):
                    self.assertNotIn(".makesContact = TRUE", definition)
        hyper = copy.deepcopy(next(row for row in pack["moves"] if row["key"] == "hyper_drill"))
        self.assertEqual(module.fields_for("hyper_drill")["power"], 120)
        hyper["source_value_selection"] = {"power": "GEN_9"}
        self.assertIsNone(module.specification(hyper))

    def test_each_mapping_can_be_first_new_id_without_using_upstream_enums(self):
        for key in KEYS:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                project = self.project(directory)
                report = gen9.apply(project, {"moves": [key]})
                row = report["entries"][0]
                self.assertEqual(row["target_id"], 938)
                self.assertTrue(module.verify(project, 938, key)["ok"])
                self.assertEqual(project.move_addition.template_for(938), module.MAPPINGS[key][0])
                self.assertEqual(gen9.verify(project, report)["status"], "pass")

    def test_mixed_batch_retains_all_old_rows_and_recovers_each_template_after_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            before, traits = project.rom.data, project.native_move_traits.layout
            report = gen9.apply(project, {"moves": ALL})
            expected_members = {"critical": [947], "slicing": [942, 944, 946],
                                "punching": [], "sheer_force": [939, 940, 941, 945]}
            for kind, added in expected_members.items():
                self.assertEqual(project.native_move_traits.layout[kind]["members"], traits[kind]["members"] + added)
            self.assertEqual(project.rom.read(project.move_addition.offset("stats"), 938 * 12),
                             before[module.STATS:module.STATS + 938 * 12])
            self.assertEqual(project.rom.read(module.ANIMATIONS, 938 * 4),
                             before[module.ANIMATIONS:module.ANIMATIONS + 938 * 4])
            for kind, old in traits.items():
                added = [move for move, key in enumerate(ALL, 938)
                         if key in module.MAPPINGS and module.MAPPINGS[key][4] == kind]
                live = project.native_move_traits.layout[kind]
                self.assertEqual(live["members"], old["members"] + added)
                self.assertEqual(project.rom.read(live["offset"] + len(live["members"]) * 2, 2), b"\xff\xff")
            self.assertEqual(gen9.verify(project, report)["status"], "pass")
            self.assertEqual([x for x in project.validate() if x["severity"] == "error"], [])
            after = project.rom.data
            project.save()
            reopened = Project.open(directory)
            for move, key in enumerate(ALL[1:], 939):
                self.assertTrue(module.verify(reopened, move, key)["ok"])
                self.assertEqual(reopened.move_addition.template_for(move), module.MAPPINGS[key][0])
            self.assertEqual([x for x in reopened.validate() if x["severity"] == "error"], [])
            reopened.rom.undo()
            self.assertEqual(reopened.rom.data, before)
            reopened.rom.redo()
            self.assertEqual(reopened.rom.data, after)

    def test_late_mixed_failure_rolls_back_every_list_and_template(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            before, update = project.rom.data, project.adapter.update_record
            def fail(table, index, fields):
                if table == "moves" and index == 944:
                    raise RomError("late protection mapping failure")
                return update(table, index, fields)
            with patch.object(project.adapter, "update_record", side_effect=fail):
                with self.assertRaisesRegex(RomError, "late protection mapping failure"):
                    gen9.apply(project, {"moves": ALL})
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.history, [])
            self.assertEqual(project.rom.allocations, [])
            self.assertFalse(project.native_move_traits.active)


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None,
                     "Optional Unicorn and verified source ROM required")
class NativeGen9BatchTests(unittest.TestCase):
    cpu = existing_tests.NativeAquaCutterTests.cpu
    execute = existing_tests.NativeAquaCutterTests.execute
    ability_power = existing_tests.NativeAquaCutterTests.ability_power
    critical = existing_tests.NativeAquaCutterTests.critical
    accuracy_bypass = existing_tests.NativeAquaCutterTests.accuracy_bypass
    protect = existing_tests.NativeAquaCutterTests.protect

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = Gen9BatchImportTests().project(directory)
            cls.source = project.rom.source
            gen9.apply(project, {"moves": ALL})
            cls.modified = project.rom.data
            cls.ids = {key: move for move, key in enumerate(ALL, 938)}

    def script(self, key, **options):
        return run_damage_script(self.modified, self.ids[key], **options)

    def test_damage_then_exact_target_stat_drop_and_unchanged_user(self):
        for key, position, expected in (("lumina_crash", 5, 4), ("pounce", 3, 5), ("chilling_water", 1, 5)):
            with self.subTest(key=key):
                result = self.script(key)
                source = run_damage_script(self.source, module.MAPPINGS[key][0])
                stages = [6] * 8
                stages[position] = expected
                self.assertEqual(result["stages_target"], stages)
                self.assertEqual(result["stages_target"], source["stages_target"])
                self.assertEqual(result["stages_user"], [6] * 8)
                damage = next(i for i, step in enumerate(result["steps"]) if step["hp_after"] < step["hp_before"])
                self.assertEqual(result["steps"][damage]["opcode"], 0x0C)
                self.assertLess(damage, len(result["steps"]) - 1)
                self.assertEqual(result["steps"][-1]["opcode"], 0x15)

    def test_target_drops_obey_sheer_force_clear_body_simple_contrary_and_floor(self):
        for key, position, magnitude in (("lumina_crash", 5, 2), ("pounce", 3, 1), ("chilling_water", 1, 1)):
            with self.subTest(key=key):
                plain = self.script(key)
                sheer = self.script(key, ability=125)
                self.assertTrue(sheer["sheer_force"])
                self.assertLess(sheer["hp"][1], plain["hp"][1])
                self.assertEqual(sheer["stages_target"], [6] * 8)
                self.assertEqual(self.script(key, defender_ability=29)["stages_target"], [6] * 8)
                defeated = self.script(key, target_hp=1)
                self.assertEqual(defeated["hp"][1], 0)
                self.assertEqual(defeated["stages_target"], [6] * 8)
                self.assertEqual(self.script(key, defender_ability=86)["stages_target"][position], 6 - 2 * magnitude)
                self.assertEqual(self.script(key, defender_ability=126)["stages_target"][position], 6 + magnitude)
                floor = [6] * 8
                floor[position] = 0
                self.assertEqual(self.script(key, target_stages=floor)["stages_target"], floor)
                for option in ("protected", "missed"):
                    blocked = self.script(key, **{option: True})
                    self.assertEqual(blocked["hp"], [200, 200])
                    self.assertEqual(blocked["stages_target"][position], 6)

    def test_kowtow_actual_normal_accuracy_bypass_sharpness_and_protect(self):
        move = self.ids["kowtow_cleave"]
        self.assertEqual(self.accuracy_bypass(move), 1)
        self.assertEqual(self.ability_power(move, power=85), 127)
        self.assertEqual(self.ability_power(move, power=85, suppressed=True), 85)
        self.assertEqual(self.critical(move, random_draw=8192), 1, "Slicing is not guaranteed critical")
        hit = self.script("kowtow_cleave", missed=True)
        self.assertLess(hit["hp"][1], 200)
        blocked = self.script("kowtow_cleave", protected=True)
        self.assertEqual(blocked["hp"], [200, 200])
        self.assertEqual(self.protect(move, True), 1)

    def test_protect_bypass_uses_flag_in_complete_check_and_actual_damage_vm(self):
        for key in ("hyper_drill", "mighty_cleave"):
            with self.subTest(key=key):
                move = self.ids[key]
                self.assertEqual(self.protect(move, True), 0)
                ordinary, protected = self.script(key), self.script(key, protected=True)
                self.assertLess(ordinary["hp"][1], 200)
                self.assertEqual(protected["hp"], ordinary["hp"])
                self.assertEqual(protected["result_flags"], ordinary["result_flags"])
                missed = self.script(key, missed=True, protected=True)
                self.assertEqual(missed["hp"], [200, 200], "Ignoring Protect preserves normal accuracy checks")
                self.assertGreater(self.ability_power(move, ability=181, power=100), 100)
        self.assertEqual(self.protect(1, True), 1)
        self.assertEqual(run_damage_script(self.modified, 1, protected=True)["hp"], [200, 200])
        self.assertEqual(self.ability_power(self.ids["mighty_cleave"], power=95), 142)
        self.assertEqual(self.ability_power(self.ids["hyper_drill"], power=120), 120)
