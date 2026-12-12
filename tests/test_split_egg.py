import struct
import sys
import tempfile
import unittest
from pathlib import Path

from gba_tool.egg_expansion import EggExpansion, SOURCE_OFFSET, SOURCE_WORDS
from gba_tool.rom import RomImage, RomError
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.project import Project
from gba_tool.capacity import apply as grow_capacity


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "artifacts/research_lib"))
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP


def native(data, species, bounded=None):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x08000000, 0x2000000)
    uc.mem_write(0x08000000, data)
    uc.mem_map(0x02000000, 0x40000)
    uc.mem_map(0x03000000, 0x8000)
    uc.reg_write(UC_ARM_REG_SP, 0x03007F00)
    uc.reg_write(UC_ARM_REG_LR, 0x03000001)
    uc.reg_write(UC_ARM_REG_R0, 0x02000000)
    uc.reg_write(UC_ARM_REG_R1, 0x02001000)
    reads = []

    def code(uc, address, size, data):
        if address == 0x03000000:
            uc.emu_stop()
        elif address == 0x0806A518:
            uc.reg_write(UC_ARM_REG_R0, species)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def read(uc, access, address, size, value, data):
        if bounded and bounded[0] <= address < bounded[1] + 4:
            reads.append((address, size))

    uc.hook_add(UC_HOOK_CODE, code)
    uc.hook_add(UC_HOOK_MEM_READ, read)
    uc.emu_start(0x080703C9, 0, count=200000)
    count = uc.reg_read(UC_ARM_REG_R0)
    result = list(struct.unpack(f"<{count}H", uc.mem_read(0x02001000, count * 2)))
    return result, reads


@unittest.skipUnless(verified_rom_path(), "verified source ROM is unavailable")
class SplitEggTests(unittest.TestCase):
    def test_unmodified_reader_rejects_first_instruction_of_second_hook_change(self):
        rom = RomImage.from_file(verified_rom_path())
        manager = EggExpansion(rom)
        self.assertEqual(manager.validate(), [])
        rom.write(0x703FC, bytes.fromhex("c046"))
        self.assertIn("native reader instructions differ", manager.validate()[0]["message"])

    def test_split_rejects_new_species_left_in_old_segment(self):
        rom = RomImage.from_file(verified_rom_path())
        manager = EggExpansion(rom)
        manager._counts = lambda: (1201, 938)
        rom.authorize(SOURCE_OFFSET, SOURCE_OFFSET + SOURCE_WORDS * 2, "test egg table")
        rom.add_free_range(0x1F80000, 0x1F88000, 255)
        manager.install_split(8)
        rom.write(SOURCE_OFFSET, struct.pack("<H", 21200))
        self.assertIn("new species marker", manager.validate()[0]["message"])

    def test_thumb_reader_original_missing_last_and_undo(self):
        rom = RomImage.from_file(verified_rom_path())
        manager = EggExpansion(rom)
        manager._counts = lambda: (1320, 1030)
        original = rom.read(SOURCE_OFFSET, SOURCE_WORDS * 2)
        words = struct.unpack(f"<{SOURCE_WORDS}H", original)
        markers = [word - 20000 for word in words if 20000 < word < 21200]
        absent = next(species for species in range(1, 1200) if species not in markers)
        original_species = (markers[0], markers[len(markers) // 2], markers[-1], absent)
        original_moves = {species: native(rom.data, species)[0] for species in original_species}
        rom.add_free_range(0x1F80000, 0x1F88000, 255)  # synthetic fixture arena only
        layout = manager.install_split(8)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(rom.read(SOURCE_OFFSET, len(original)), original)
        payload = struct.pack("<8H", 21200, 33, 938, 21319, 45, 52, 73, 65535)
        with rom.transaction("test split records"):
            rom.write(layout["table"], payload)
        self.assertEqual(manager.validate(), [])
        for species, moves in original_moves.items():
            self.assertEqual(native(rom.data, species)[0], moves)
        bounded = (0x08000000 + layout["table"], 0x08000000 + layout["table"] + 16)
        for species, expected in ((1200, [33, 938]), (1319, [45, 52, 73]), (1201, [])):
            actual, reads = native(rom.data, species, bounded)
            self.assertEqual(actual, expected)
            self.assertTrue(reads)
            self.assertTrue(all(bounded[0] <= at and at + size <= bounded[1] for at, size in reads))
        rom.undo()
        self.assertEqual(native(rom.data, 1200, bounded)[0], [])
        rom.undo()
        self.assertFalse(manager.split_active)
        self.assertEqual(manager.validate(), [])
        rom.redo()
        rom.redo()
        self.assertEqual(native(rom.data, 1319, bounded)[0], [45, 52, 73])

    def test_project_save_reopen_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x1F88000,
                                 "TEST-ONLY fixture arena; FF bytes do not prove gameplay safety")
            original = project.rom.data
            project.egg_expansion.install_split(8)
            installed = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, installed)
            self.assertEqual(reopened.egg_expansion.validate(), [])
            reopened.rom.undo()
            self.assertEqual(reopened.rom.data, original)
            self.assertEqual(reopened.egg_expansion.validate(), [])
            reopened.rom.redo()
            self.assertEqual(reopened.rom.data, installed)

    def test_editor_old_and_new_species_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY fixture arena; FF bytes do not prove gameplay safety")
            grow_capacity(project, {"species": 2})
            before = project.rom.read(SOURCE_OFFSET, SOURCE_WORDS * 2)
            source_lists = project.adapter._egg_lists()
            # Exercise an existing unsplit project containing a newly added species.
            old_species = next(key for key, value in source_lists.items() if value)
            project.adapter.update_record("egg", old_species, {"moves": []})
            project.adapter.update_record("egg", 1200, {"moves": [33]})
            edited = project.rom.data
            self.assertFalse(project.egg_expansion.active)
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.adapter.get_record("egg", 1200)["moves"], [33])
            with self.assertRaisesRegex(RomError, "already contains new species"):
                reopened.egg_expansion.install_split(32)
            self.assertEqual(reopened.rom.data, edited)
            project.rom.undo()
            project.rom.undo()
            self.assertEqual(project.rom.read(SOURCE_OFFSET, SOURCE_WORDS * 2), before)
            project.egg_expansion.install_split(32)
            project.adapter.update_record("egg", 1200, {"moves": [33, 45]})
            project.adapter.update_record("egg", 1201, {"moves": list(range(1, 17))})
            self.assertEqual(project.rom.read(SOURCE_OFFSET, SOURCE_WORDS * 2), before)
            self.assertEqual(project.adapter.get_record("egg", 1200)["moves"], [33, 45])
            self.assertEqual(native(project.rom.data, 1201)[0], list(range(1, 17)))
            self.assertEqual({k: v for k, v in project.adapter._egg_lists().items() if k < 1200}, source_lists)
            installed = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, installed)
            self.assertEqual(reopened.adapter.get_record("egg", 1201)["moves"], list(range(1, 17)))
            self.assertEqual(reopened.egg_expansion.validate(), [])
            reopened.rom.undo()
            self.assertEqual(reopened.adapter.get_record("egg", 1201)["moves"], [])
            reopened.rom.redo()
            self.assertEqual(reopened.rom.data, installed)


if __name__ == "__main__":
    unittest.main()
