"""Source identity, preserved original rows and transactional Girafarig extension."""

import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9, legacy_girafarig
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path

RESEARCH_LIB = Path(__file__).resolve().parents[1] / "artifacts/research_lib"


class GirafarigEvidenceTests(unittest.TestCase):
    def test_independent_evolution_and_level_evidence(self):
        self.assertEqual(legacy_girafarig._evidence(), legacy_girafarig.gen9_learnsets.COMMIT)

    @unittest.skipUnless(verified_rom_path() and (RESEARCH_LIB / "unicorn").exists(), "ROM or Unicorn unavailable")
    def test_native_learning_and_reminder_keep_both_moves_and_full_width_id(self):
        sys.path.insert(0, str(RESEARCH_LIB))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
            from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR
        finally:
            sys.path.remove(str(RESEARCH_LIB))
        rom = Path(verified_rom_path()).read_bytes()
        table = struct.unpack_from("<I", rom, 0x1D6A978)[0]
        for level, known, expected in ((31, [], []), (32, [], [428, 975]),
                                       (50, [], [428, 975, 242]), (50, [975], [428, 242])):
            cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            cpu.mem_map(0x08000000, 0x2000000)
            cpu.mem_write(0x08000000, rom)
            cpu.mem_map(0x02000000, 0x40000)
            cpu.mem_map(0x03000000, 0x8000)
            cpu.mem_write(0x02000120, struct.pack("<H", 203))
            cpu.mem_write(0x0200012C, struct.pack("<4H", *(known + [0] * (4 - len(known)))))
            cpu.mem_write(table + 203 * 4, struct.pack("<I", 0x02002000))
            cpu.mem_write(0x02002000, struct.pack("<HBHBHB", 428, 32, 975, 32, 242, 37) + b"\0\0\xff")
            offered = []

            def hook(uc, address, size, context):
                if address == 0x09D380A4:
                    uc.reg_write(UC_ARM_REG_R0, level)
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                elif address == 0x09D6A9D8:
                    offered.append(uc.reg_read(UC_ARM_REG_R1))
                    uc.reg_write(UC_ARM_REG_R0, uc.reg_read(UC_ARM_REG_R1))
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                elif address == 0x09D6A77C:
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                elif address == 0x03000000:
                    uc.emu_stop()

            cpu.hook_add(UC_HOOK_CODE, hook)

            def call(address, argument):
                cpu.reg_write(UC_ARM_REG_R0, 0x02000100)
                cpu.reg_write(UC_ARM_REG_R1, argument)
                cpu.reg_write(UC_ARM_REG_SP, 0x03007E00)
                cpu.reg_write(UC_ARM_REG_LR, 0x03000001)
                cpu.emu_start(address | 1, 0x03000002, count=100000)
                return cpu.reg_read(UC_ARM_REG_R0)

            count = call(0x09D6A8E2, 0x02001000)
            actual = list(struct.unpack("<" + str(count) + "H", cpu.mem_read(0x02001000, 2 * count)))
            self.assertEqual(actual, expected)
            if level == 32 and not known:
                for first in (1, 0, 0):
                    call(0x09D6A810, first)
                self.assertEqual(offered, [428, 975])


@unittest.skipUnless(verified_rom_path(), "verified ROM unavailable")
class GirafarigImportTests(unittest.TestCase):
    def test_actual_import_preserves_original_moves_and_rolls_back(self):
        with tempfile.TemporaryDirectory(prefix="ue56-girafarig-") as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY arena; not a gameplay safety inference")
            report = gen9.apply(project, {"species": ["farigiraf"], "moves": ["twin_beam"],
                                          "abilities": ["earth_eater", "cud_chew", "armor_tail"]},
                                aliases={"sap_sipper": "食草"})
            before = project.rom.data
            planned = legacy_girafarig.plan(project, report)
            self.assertEqual(planned["species_id"], 203)
            self.assertIn({"move": 428, "level": 32}, planned["new_levels"])
            self.assertIn({"move": planned["twin_beam"], "level": 32}, planned["new_levels"])
            self.assertEqual([x for x in planned["new_levels"] if x["move"] != planned["twin_beam"]],
                             planned["previous_levels"])
            with self.assertRaisesRegex(RomError, "changed since"):
                legacy_girafarig.apply(project, report, "0" * 64)
            self.assertEqual(project.rom.data, before)
            original_update = project.adapter.update_record

            def fail_evolution(table, index, fields):
                if table == "evolutions" and index == 203:
                    raise RomError("injected failure")
                return original_update(table, index, fields)

            with patch.object(project.adapter, "update_record", side_effect=fail_evolution):
                with self.assertRaisesRegex(RomError, "injected"):
                    legacy_girafarig.apply(project, report, planned["working_sha256"])
            self.assertEqual(project.rom.data, before)
            result = legacy_girafarig.apply(project, report, planned["working_sha256"])
            self.assertTrue(result["applied"])
            self.assertEqual(result["working_sha256_after"], hashlib.sha256(project.rom.data).hexdigest())
            self.assertEqual(project.adapter.get_record("evolutions", 203)["evolutions"][0], result["evolution"])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.adapter.get_record("level_up", 203)["moves"], result["new_levels"])
            self.assertEqual(reopened.adapter.get_record("evolutions", 203)["evolutions"][0], result["evolution"])


if __name__ == "__main__":
    unittest.main()
