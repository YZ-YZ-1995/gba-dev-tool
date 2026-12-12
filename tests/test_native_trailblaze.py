"""Trailblaze import and actual native damage/secondary bytecode execution."""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, gen9
from gba_tool import native_gen9_moves as module
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(verified_rom_path() is not None, "Verified local source ROM required")
class TrailblazeImportTests(unittest.TestCase):
    def project(self, directory):
        project = Project.create(verified_rom_path(), directory)
        project.approve_free(0x1F80000, 0x2000000,
                             "TEST-ONLY fixture; FF bytes do not authorize production space")
        return project

    def test_pinned_source_has_contact_and_guaranteed_user_speed_secondary(self):
        raw = (ROOT / "references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_TRAILBLAZE]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        for expected in (".makesContact = TRUE", ".metronomeBanned = TRUE",
                         ".moveEffect = MOVE_EFFECT_STAT_PLUS", ".speed = 1",
                         ".self = TRUE", ".chance = 100"):
            self.assertIn(expected, definition)
        row = next(row for row in gen9.load_pack()["moves"] if row["key"] == module.TRAIL_KEY)
        mapping = module.specification(row)
        self.assertEqual(mapping["effect_template"], 488)
        self.assertFalse(mapping["full_battle_verified"])
        self.assertTrue(any("挥指" in note for note in mapping["effect_limitations"]))
        for field, value in (("power", 60), ("accuracy", 0), ("priority", 1)):
            changed = copy.deepcopy(row)
            changed["fields"][field] = value
            self.assertIsNone(module.specification(changed))

    def test_first_and_later_ids_preserve_old_rows_traits_reopen_and_undo(self):
        for selection, move, name in ((["trailblaze"], 938, "起草"),
                (["axe_kick", {"key": "trailblaze", "name": "起草测试"}], 939, "起草测试")):
            with self.subTest(move=move), tempfile.TemporaryDirectory() as directory:
                project = self.project(directory)
                before = project.rom.data
                old = project.native_move_traits.layout
                planned = gen9.plan(project, {"moves": selection})["entries"][-1]
                self.assertEqual((planned["target_id"], planned["effect_template"]), (move, 488))
                self.assertEqual(planned["fields"], {**module.TRAIL_FIELDS, "name": name})
                self.assertEqual(planned["native_effects"],
                                 ["damage_then_user_speed_plus_one", "sheer_force_secondary_handling"])
                report = gen9.apply(project, {"moves": selection})
                self.assertTrue(module.verify(project, move, module.TRAIL_KEY)["ok"])
                self.assertEqual(project.rom.read(project.move_addition.offset("stats") + move * 12, 12),
                                 bytes.fromhex("04320c641464000033130009"))
                for kind in ("critical", "slicing", "punching"):
                    self.assertEqual(project.native_move_traits.layout[kind], old[kind])
                self.assertEqual(project.native_move_traits.layout["sheer_force"]["members"],
                                 old["sheer_force"]["members"] + [move])
                self.assertEqual(project.rom.read(project.move_addition.offset("stats"), 938 * 12),
                                 before[module.STATS:module.STATS + 938 * 12])
                self.assertEqual(project.rom.read(module.ANIMATIONS, 938 * 4),
                                 before[module.ANIMATIONS:module.ANIMATIONS + 938 * 4])
                self.assertEqual(gen9.verify(project, report)["status"], "pass")
                self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
                after = project.rom.data
                project.save()
                reopened = Project.open(directory)
                self.assertTrue(module.verify(reopened, move, module.TRAIL_KEY)["ok"])
                self.assertEqual(reopened.move_addition.template_for(move), 488)
                self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
                existing = gen9.plan(reopened, {"moves": [{"key": "trailblaze", "name": name}]})["entries"][0]
                self.assertEqual((existing["action"], existing["target_id"]), ("exists", move))
                self.assertEqual(existing["effect_mapping"], module.TRAIL_KEY)
                reopened.rom.undo()
                self.assertEqual(reopened.rom.data, before)
                reopened.rom.redo()
                self.assertEqual(reopened.rom.data, after)

    def test_late_failure_rolls_back_capacity_bytes_and_sheer_force_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            before = project.rom.data
            update = project.adapter.update_record
            def fail_after_numeric(table, index, fields):
                if table == "moves" and index == 939:
                    raise RomError("late speed failure")
                return update(table, index, fields)
            with patch.object(project.adapter, "update_record", side_effect=fail_after_numeric):
                with self.assertRaisesRegex(RomError, "late speed failure"):
                    gen9.apply(project, {"moves": ["axe_kick", "trailblaze"]})
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, [])
            self.assertEqual(project.rom.history, [])
            self.assertFalse(project.native_move_traits.active)

    def test_inert_existing_name_and_unrelated_traits_cannot_claim_the_mechanism(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.project(directory)
            capacity.apply(project, {"moves": 1})
            project.adapter.update_record("moves", 938, {**module.TRAIL_FIELDS, "name": "起草"})
            row = gen9.plan(project, {"moves": ["trailblaze"]})["entries"][0]
            self.assertEqual(row["effect_status"], "existing_mechanism_unverified")
            self.assertFalse(row["native_execution_verified"])
            self.assertNotIn("effect_mapping", row)
            project.rom.undo()
            project.native_move_traits.extend({"critical": [938]})
            before = project.rom.data
            with self.assertRaisesRegex(RomError, "unrelated move traits"):
                module.install(project, 938, {"name": "起草"}, module.TRAIL_KEY)
            self.assertEqual(project.rom.data, before)


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None,
                     "Optional Unicorn and verified source ROM required")
class NativeTrailblazeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY native Trailblaze execution fixture")
            cls.source = project.rom.source
            gen9.apply(project, {"moves": ["axe_kick", "trailblaze", "aqua_cutter", "flower_trick"]})
            cls.modified = project.rom.data
            cls.move = 939

    def run_move(self, source=False, **options):
        return run_damage_script(self.source if source else self.modified,
                                 488 if source else self.move, **options)

    def test_actual_dispatch_damage_precedes_user_speed_boost(self):
        original, result = self.run_move(source=True), self.run_move()
        self.assertEqual(result["initial_script"], 0x09D0600F)
        self.assertEqual(result["stop"], "secondary_processed")
        self.assertEqual(result["hp"], [200, 177])
        self.assertEqual(result["stages_user"], [6, 6, 6, 7, 6, 6, 6, 6])
        self.assertEqual(result["stages_target"], [6] * 8)
        self.assertEqual(result["steps"], original["steps"])
        damage = next(i for i, step in enumerate(result["steps"]) if step["hp_before"] != step["hp_after"])
        speed = next(i for i, step in enumerate(result["steps"]) if step["speed_before"] != step["speed_after"])
        self.assertLess(damage, speed)
        self.assertEqual(result["steps"][damage]["opcode"], 0x0C)
        self.assertEqual(result["steps"][speed]["opcode"], 0x15)
        self.assertFalse(result["native_stubs"])
        self.assertTrue(result["controller_ack_only"])
        old_after = run_damage_script(self.modified, 488)
        self.assertEqual(old_after, original, "Original Flame Charge still uses its complete old effect path")

    def test_sheer_force_executes_damage_bonus_and_suppresses_user_speed(self):
        original, result = self.run_move(source=True, ability=125), self.run_move(ability=125)
        self.assertEqual(result["hp"], [200, 171])
        self.assertTrue(result["sheer_force"])
        self.assertEqual(result["stages_user"], [6] * 8)
        self.assertEqual(result["steps"], original["steps"])
        self.assertGreater(result["hp"][1], 0)
        numeric = run_damage_script(self.modified, 938, ability=125)
        self.assertFalse(numeric["sheer_force"], "Numerical-only Torch Song gains no unimplemented secondary")

    def test_stage_cap_simple_contrary_and_fainted_target(self):
        for ability, initial, hp, stage in ((0, 12, 200, 12), (86, 6, 200, 8),
                                          (126, 6, 200, 5), (0, 6, 1, 7)):
            with self.subTest(ability=ability, initial=initial, hp=hp):
                options = {"ability": ability, "initial_stage": initial, "target_hp": hp}
                source, result = self.run_move(source=True, **options), self.run_move(**options)
                self.assertEqual(result["stages_user"][3], stage)
                self.assertEqual(result["stages_target"], [6] * 8)
                self.assertEqual(result["steps"], source["steps"])
                if hp == 1:
                    self.assertEqual(result["hp"][1], 0)

    def test_contact_bonus_and_grass_absorption_use_actual_native_paths(self):
        contact = self.run_move(ability=181)
        self.assertEqual(contact["hp"], [200, 171], "Contact Trailblaze receives native Tough Claws")
        self.assertEqual(contact["stages_user"][3], 7)
        grass_absorbed = self.run_move(defender_ability=157)
        self.assertEqual(grass_absorbed["stop"], "move_end")
        self.assertEqual(grass_absorbed["hp"], [200, 200])
        self.assertEqual(grass_absorbed["stages_user"], [6] * 8)
        self.assertEqual(grass_absorbed["stages_target"], [6, 7, 6, 6, 6, 6, 6, 6])
        fire_control = self.run_move(source=True, defender_ability=157)
        self.assertEqual(fire_control["hp"], [200, 177], "Native Fire template is not absorbed by Sap Sipper")
        self.assertEqual(fire_control["stages_user"][3], 7)

    def test_protect_or_actual_accuracy_miss_blocks_damage_and_speed(self):
        for option in ("protected", "missed"):
            with self.subTest(option=option):
                source, result = self.run_move(source=True, **{option: True}), self.run_move(**{option: True})
                self.assertEqual(result["stop"], "move_end")
                self.assertEqual(result["hp"], [200, 200])
                self.assertEqual(result["stages_user"][3], 6)
                self.assertEqual(result["result_flags"] & 1, 1)
                self.assertEqual(result["steps"], source["steps"])
