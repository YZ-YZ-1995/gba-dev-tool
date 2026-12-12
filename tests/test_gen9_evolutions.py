"""Complete source conditions, explicit actual IDs and atomic evolution writes."""

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9_evolutions as evolution
from gba_tool.capacity import apply as grow_capacity
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path


HAS_SOURCES = evolution.PROVENANCE_PATH.exists() and evolution.LEARNSETS_PATH.exists()


@unittest.skipUnless(HAS_SOURCES, "pinned evolution sources are unavailable")
class EvolutionEvidenceTests(unittest.TestCase):
    def test_all_40_expressions_43_branches_are_classified_with_full_source_conditions(self):
        report = evolution.audit_evolutions()
        self.assertEqual(report["expression_count"], 40)
        self.assertEqual(report["branch_count"], 43)
        self.assertEqual(report["expression_counts"],
                         {"direct": 31, "needs_new_mechanism": 8, "unconfirmed": 1})
        self.assertEqual(report["branch_counts"],
                         {"direct": 32, "needs_new_mechanism": 10, "unconfirmed": 1})
        rows = {row["key"]: row for row in report["expressions"]}
        self.assertEqual([branch["native_method"] for branch in rows["lechonk"]["branches"]], [22, 23])
        self.assertEqual(rows["dipplin"]["branches"][0]["native_method"], 16)
        self.assertEqual(rows["greavard"]["status"], "unconfirmed")
        self.assertIn("18:00", rows["greavard"]["branches"][0]["reason"])
        self.assertIn("needs_multiplayer", json.dumps(rows["finizen"]["branches"][0]["pokeapi_rows"]))
        self.assertIn("EC%100", rows["tandemaus"]["branches"][0]["reason"])
        self.assertEqual(rows["gimmighoul"]["branches"][0]["conditions"],
                         [["IF_BAG_ITEM_COUNT", "ITEM_GIMMIGHOUL_COIN", "999"]])
        for key in ("pawmo", "bramblin", "rellor", "finizen", "tandemaus", "charcadet", "gimmighoul", "poltchageist"):
            self.assertEqual(rows[key]["status"], "needs_new_mechanism")
        for row in report["expressions"]:
            for branch in row["branches"]:
                self.assertTrue(branch["raw"])
                self.assertTrue(branch["pokeapi_rows"])
                if row["status"] == "direct":
                    self.assertEqual(len(branch["matched_pokeapi_row_ids"]), 1)

    def test_changed_pinned_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "provenance.json"
            path.write_bytes(evolution.PROVENANCE_PATH.read_bytes() + b"\n")
            with patch.object(evolution, "PROVENANCE_PATH", path):
                with self.assertRaisesRegex(RomError, "SHA-256"):
                    evolution.audit_evolutions()

    def test_parser_keeps_all_nested_conditions_and_rejects_unknown_fields(self):
        raw = "EVOLUTION({EVO_LEVEL, 0, SPECIES_TEST, CONDITIONS({IF_BAG_ITEM_COUNT, ITEM_TEST, 999}, {IF_TIME, TIME_NIGHT})})"
        branches = evolution._branches(raw)
        self.assertEqual(branches[0]["conditions"],
                         [["IF_BAG_ITEM_COUNT", "ITEM_TEST", "999"], ["IF_TIME", "TIME_NIGHT"]])
        for raw in ("EVOLUTION({EVO_LEVEL, 1, SPECIES_TEST, X, Y})", "EVOLUTION({EVO_LEVEL, 1, SPECIES_TEST)"):
            with self.assertRaises(RomError):
                evolution._branches(raw)


@unittest.skipUnless(HAS_SOURCES and verified_rom_path(), "verified ROM or evolution sources unavailable")
class EvolutionImportTests(unittest.TestCase):
    def test_complete_actual_ids_native_bytes_atomic_failures_save_reopen_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY evolution arena; no gameplay safety inference")
            grow_capacity(project, {"species": 13, "moves": 2})
            symbols = ["SPECIES_SPRIGATITO", "SPECIES_FLORAGATO", "SPECIES_LECHONK",
                       "SPECIES_OINKOLOGNE_M", "SPECIES_OINKOLOGNE_F", "SPECIES_DIPPLIN",
                       "SPECIES_HYDRAPPLE", "SPECIES_CAPSAKID", "SPECIES_SCOVILLAIN",
                       "SPECIES_TADBULB", "SPECIES_BELLIBOLT", "SPECIES_CETODDLE", "SPECIES_CETITAN"]
            identities, _, _, _, _ = evolution._references()
            allocated = [row["id"] for row in project.adapter.records("species") if row["id"] >= 1200]
            actual = dict(zip(symbols, allocated))
            for symbol, target in actual.items():
                fields = {"name": identities[symbol]["name_zh"]}
                if symbol in ("SPECIES_OINKOLOGNE_M", "SPECIES_OINKOLOGNE_F"):
                    fields["gender_ratio"] = 0 if symbol.endswith("_M") else 254
                project.adapter.update_record("species", target, fields)
            # Deliberately use the second real new slot; no preallocation index is guessed.
            moves = [row["id"] for row in project.adapter.records("moves") if row["id"] >= 938]
            dragon_cheer = moves[-1]
            self.assertGreaterEqual(dragon_cheer, 939)
            from gba_tool.gen9_learnsets import _references as learning_references
            move_identities, _ = learning_references()
            project.adapter.update_record("moves", dragon_cheer,
                                          {"name": move_identities["MOVE_DRAGON_CHEER"]["names_zh"][0]})
            explicit_moves = {"MOVE_DRAGON_CHEER": dragon_cheer}
            item_catalog = project.adapter.records("items")
            stones = {"ITEM_FIRE_STONE": "火之石", "ITEM_THUNDER_STONE": "雷之石", "ITEM_ICE_STONE": "冰之石"}
            explicit_items = {}
            for symbol, name in stones.items():
                ids = [row["id"] for row in item_catalog if row["name"] == name]
                self.assertEqual(len(ids), 1)
                explicit_items[symbol] = ids[0]
            selected = ["SPECIES_SPRIGATITO", "SPECIES_LECHONK", "SPECIES_DIPPLIN",
                        "SPECIES_CAPSAKID", "SPECIES_TADBULB", "SPECIES_CETODDLE"]
            before, allocations, history = project.rom.data, project.rom.allocations.copy(), len(project.rom.history)
            read = project.rom.read

            def changed_engine(at, size):
                data = read(at, size)
                return bytes([data[0] ^ 1]) + data[1:] if at == 0x6D098 else data

            with patch.object(project.rom, "read", side_effect=changed_engine):
                with self.assertRaisesRegex(RomError, "implementation changed"):
                    evolution.plan_evolutions(project, selected, actual, explicit_items, explicit_moves)
            stone_callback = project.adapter.catalogs._item_offset() + explicit_items["ITEM_FIRE_STONE"] * 44 + 28

            def changed_stone_callback(at, size):
                return b"\0\0\0\0" if at == stone_callback and size == 4 else read(at, size)

            with patch.object(project.rom, "read", side_effect=changed_stone_callback):
                self.assertTrue(evolution.plan_evolutions(project, selected, actual, explicit_items, explicit_moves)["refused"])
                with self.assertRaisesRegex(RomError, "without writes"):
                    evolution.import_evolutions(project, selected, actual, explicit_items, explicit_moves)
            self.assertEqual(project.rom.data, before)
            missing_female = {key: value for key, value in actual.items() if key != "SPECIES_OINKOLOGNE_F"}
            cases = [(selected, missing_female, explicit_items, explicit_moves),
                     (selected, actual, {}, explicit_moves), (selected, actual, explicit_items, {}),
                     (["SPECIES_CHARCADET"], actual, explicit_items, explicit_moves),
                     (["SPECIES_GREAVARD"], actual, explicit_items, explicit_moves),
                     (["SPECIES_FINIZEN"], actual, explicit_items, explicit_moves)]
            for sources, species, items, moves in cases:
                plan = evolution.plan_evolutions(project, sources, species, items, moves)
                self.assertTrue(plan["refused"])
                with self.assertRaisesRegex(RomError, "without writes"):
                    evolution.import_evolutions(project, sources, species, items, moves)
                self.assertEqual(project.rom.data, before)
                self.assertEqual(project.rom.allocations, allocations)
                self.assertEqual(len(project.rom.history), history)
            wrong_items = {**explicit_items, "ITEM_FIRE_STONE": explicit_items["ITEM_THUNDER_STONE"]}
            self.assertTrue(evolution.plan_evolutions(project, selected, actual, wrong_items, explicit_moves)["refused"])
            duplicate_forms = {**actual, "SPECIES_OINKOLOGNE_F": actual["SPECIES_OINKOLOGNE_M"]}
            with self.assertRaisesRegex(RomError, "distinct form"):
                evolution.plan_evolutions(project, selected, duplicate_forms, explicit_items, explicit_moves)
            project.adapter.update_record("species", actual["SPECIES_OINKOLOGNE_F"], {"gender_ratio": 0})
            self.assertTrue(evolution.plan_evolutions(project, selected, actual, explicit_items, explicit_moves)["refused"])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            update = project.adapter.update_record

            def fail_second(kind, target, fields):
                if kind == "evolutions" and target == actual["SPECIES_LECHONK"]:
                    raise RomError("injected second-species evolution failure")
                return update(kind, target, fields)

            with project.rom.transaction("Caller catches a failed nested batch"):
                with patch.object(project.adapter, "update_record", side_effect=fail_second):
                    with self.assertRaisesRegex(RomError, "second-species"):
                        evolution.import_evolutions(project, selected, actual, explicit_items, explicit_moves)
                self.assertEqual(project.rom.data, before)
                self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(len(project.rom.history), history)

            def corrupt_readback(kind, target, fields):
                result = update(kind, target, fields)
                if kind == "evolutions" and target == actual["SPECIES_SPRIGATITO"]:
                    at = project.adapter._evolution_location(target)[0]
                    project.rom.write(at + 2, b"\x11")
                return result

            with patch.object(project.adapter, "update_record", side_effect=corrupt_readback):
                with self.assertRaisesRegex(RomError, "bytes differ"):
                    evolution.import_evolutions(project, selected, actual, explicit_items, explicit_moves)
            self.assertEqual(project.rom.data, before)
            report = evolution.import_evolutions(project, selected, actual, explicit_items, explicit_moves)
            self.assertTrue(report["applied"])
            for row in report["ready"]:
                entries = row["fields"]["evolutions"]
                expected = b"".join(struct.pack("<BBHHH", *(entry[key] for key in
                                     ("method", "qualifier", "parameter", "target", "auxiliary"))) for entry in entries)
                expected += bytes(40 - len(expected))
                self.assertEqual(project.rom.read(row["offset"], 40), expected)
            self.assertEqual(project.adapter.get_record("evolutions", actual["SPECIES_DIPPLIN"])["evolutions"][0]["parameter"], dragon_cheer)
            lechonk = project.adapter.get_record("evolutions", actual["SPECIES_LECHONK"])["evolutions"]
            self.assertEqual([(row["method"], row["target"]) for row in lechonk[:2]],
                             [(22, actual["SPECIES_OINKOLOGNE_M"]), (23, actual["SPECIES_OINKOLOGNE_F"])])
            self.check_native_selector(project, actual, explicit_items, dragon_cheer)
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
            installed = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, installed)
            self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
            reopened.rom.undo()
            self.assertEqual(reopened.rom.data, before)
            reopened.rom.redo()
            self.assertEqual(reopened.rom.data, installed)

    def check_native_selector(self, project, species, items, dragon_cheer):
        """Run the real selector against imported tables; Pokemon lookups are stubs.

        No fixture evolution rows or table pointers are installed. This exercises
        capacity's current table location and the actual explicit IDs we wrote.
        It does not claim a menu/animation/savegame evolution play-through.
        """
        research = evolution.ROOT / "artifacts/research_lib"
        if not (research / "unicorn").exists():
            return
        sys.path.insert(0, str(research))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
            from unicorn import arm_const as ac
        finally:
            sys.path.remove(str(research))
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, project.rom.data)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        state = {}

        def hook(uc, address, size, unused):
            if address == 0x03000000:
                uc.emu_stop()
                return
            value = None
            if address == 0x0806A518:
                field = uc.reg_read(ac.UC_ARM_REG_R1)
                values = {0: 0, 11: state["species"], 12: 0, 0x38: state.get("level", 30),
                          0x20: 220, 0x17: 200,
                          **{0xD + index: move for index, move in enumerate(state.get("moves", [0, 0, 0, 0]))}}
                self.assertIn(field, values)
                value = values[field]
            elif address in (0x080D74DC, 0x0806D070, 0x082E7BE0, 0x0802F588):
                value = 0
            elif address == 0x08069FC4:
                value = state.get("gender", 0)
            if value is not None:
                uc.reg_write(ac.UC_ARM_REG_R0, value)
                uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))

        cpu.hook_add(UC_HOOK_CODE, hook)
        cases = [("SPECIES_SPRIGATITO", {"level": 15}, 0),
                 ("SPECIES_SPRIGATITO", {"level": 16}, species["SPECIES_FLORAGATO"]),
                 ("SPECIES_LECHONK", {"level": 17, "gender": 0}, 0),
                 ("SPECIES_LECHONK", {"level": 18, "gender": 0}, species["SPECIES_OINKOLOGNE_M"]),
                 ("SPECIES_LECHONK", {"level": 18, "gender": 254}, species["SPECIES_OINKOLOGNE_F"]),
                 ("SPECIES_LECHONK", {"level": 18, "gender": 255}, 0),
                 ("SPECIES_DIPPLIN", {"moves": [0, 0, 0, dragon_cheer]}, species["SPECIES_HYDRAPPLE"]),
                 ("SPECIES_DIPPLIN", {"moves": [dragon_cheer - 1, 0, 0, 0]}, 0),
                 ("SPECIES_DIPPLIN", {"moves": [dragon_cheer, 0, 0, 0], "mode": 2}, 0),
                 ("SPECIES_TADBULB", {"item": items["ITEM_THUNDER_STONE"], "mode": 2}, species["SPECIES_BELLIBOLT"]),
                 ("SPECIES_TADBULB", {"item": items["ITEM_FIRE_STONE"], "mode": 2}, 0),
                 ("SPECIES_TADBULB", {"item": items["ITEM_THUNDER_STONE"], "mode": 0}, 0),
                 ("SPECIES_CAPSAKID", {"item": items["ITEM_FIRE_STONE"], "mode": 2}, species["SPECIES_SCOVILLAIN"]),
                 ("SPECIES_CETODDLE", {"item": items["ITEM_ICE_STONE"], "mode": 2}, species["SPECIES_CETITAN"])]
        for symbol, inputs, expected in cases:
            state.clear()
            state.update(inputs, species=species[symbol])
            cpu.mem_write(0x02000000, bytes(100))
            for register in (ac.UC_ARM_REG_R4, ac.UC_ARM_REG_R5, ac.UC_ARM_REG_R6,
                             ac.UC_ARM_REG_R7, ac.UC_ARM_REG_R8, ac.UC_ARM_REG_R9,
                             ac.UC_ARM_REG_R10, ac.UC_ARM_REG_R11):
                cpu.reg_write(register, 0)
            cpu.reg_write(ac.UC_ARM_REG_R0, 0x02000000)
            cpu.reg_write(ac.UC_ARM_REG_R1, inputs.get("mode", 0))
            cpu.reg_write(ac.UC_ARM_REG_R2, inputs.get("item", 0))
            cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007F00)
            cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
            cpu.emu_start(0x0806D099, 0x0A000000, count=100000)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), 0x03000000)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), expected, (symbol, inputs))


if __name__ == "__main__":
    unittest.main()
