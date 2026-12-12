from pathlib import Path
import sys
import tempfile
import unittest

from gba_tool import capacity
from gba_tool.project import Project
from gba_tool.rom import GBA_BASE
from gba_tool.rom_profiles import verified_rom_path


class ExpandedCryMappingTests(unittest.TestCase):
    def test_native_lookup_preserves_existing_cries_after_growth(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified UE55 source ROM unavailable")
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts" / "research_lib"))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
            from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_SP
        except ImportError:
            self.skipTest("Optional Unicorn research dependency unavailable")
        with tempfile.TemporaryDirectory(prefix="gba-cry-map-") as temporary:
            project = Project.create(source, Path(temporary) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST ONLY allocation fixture; not gameplay free-space evidence")
            project.add_species({"name": "新种"})
            project.cries.copy_cry(2, 277)
            project.cries.copy_cry(3, 1200)
            capacity.apply(project, {"species": 2})
            from gba_tool.species_native_limits import LIMITS
            for at in LIMITS:
                self.assertEqual(int.from_bytes(project.rom.read(at, 4), "little"), 1201)
            machine = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            machine.mem_map(GBA_BASE, len(project.rom.data))
            machine.mem_write(GBA_BASE, project.rom.data)
            machine.mem_map(0x02000000, 0x40000)
            for species, expected in ((277, 1), (1200, 2), (1201, 0)):
                with self.subTest(species=species):
                    machine.reg_write(UC_ARM_REG_R0, species - 1)
                    machine.reg_write(UC_ARM_REG_LR, 0x02000001)
                    machine.reg_write(UC_ARM_REG_SP, 0x0203FFF0)
                    machine.emu_start(GBA_BASE + 0x6D511, 0x02000000, count=100)
                    self.assertEqual(machine.reg_read(UC_ARM_REG_R0), expected)
            self.assertEqual(capacity.verify(project)["status"], "pass")
            expected = project.rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, expected)
            self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
            reopened.rom.undo()
            for at in LIMITS:
                self.assertEqual(int.from_bytes(reopened.rom.read(at, 4), "little"), 1200)
            reopened.rom.redo()
            self.assertEqual(reopened.rom.data, expected)
