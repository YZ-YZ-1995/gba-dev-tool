from pathlib import Path
import struct
import sys
import unittest

from gba_tool.project import Project
from gba_tool.rom import GBA_BASE, RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.species_native_limits import EVIDENCE, LIMITS, SpeciesNativeLimits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts" / "research_lib"))
try:
    import unicorn
    from unicorn import arm_const
except ImportError:
    unicorn = None


class SpeciesNativeLimitTests(unittest.TestCase):
    def manager(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified local UE55 source ROM required")
        rom = RomImage.from_file(source)
        return rom, SpeciesNativeLimits(rom)

    def test_fingerprint_authorization_and_invalid_counts(self):
        with self.assertRaises(RomError):
            SpeciesNativeLimits(RomImage(bytes(192)))
        rom, manager = self.manager()
        self.assertEqual([(a, b) for a, b, _ in rom.regions], [(at, at + 4) for at in LIMITS])
        for count in (0, -1, 121, True, "120", 1.0):
            with self.subTest(count=count), self.assertRaises(RomError):
                manager.apply(count)
        self.assertFalse(manager.apply(1)["changed"])
        self.assertEqual(rom.history, [])
        self.assertEqual(rom.data, rom.source)

    def test_outer_rollback_undo_redo_and_journal_replay(self):
        rom, manager = self.manager()
        with self.assertRaisesRegex(RuntimeError, "forced"):
            with rom.transaction("whole expansion"):
                manager.apply(120)
                raise RuntimeError("forced")
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.history, [])
        with rom.transaction("whole expansion"):
            manager.apply(120)
        self.assertEqual(len(rom.history), 1)
        self.assertEqual(manager.validate(), [])
        expected = rom.data
        rom.undo()
        self.assertEqual(rom.data, rom.source)
        rom.redo()
        self.assertEqual(rom.data, expected)
        fresh, fresh_manager = self.manager()
        project = object.__new__(Project)
        project.rom = fresh
        project._replay(Project._serialize(rom.history[0]))
        self.assertEqual(fresh.data, expected)
        self.assertEqual(fresh_manager.validate(), [])
        with self.assertRaisesRegex(RomError, "shrink"):
            manager.apply(2)

    def test_partial_limit_or_modified_instructions_are_refused(self):
        rom, manager = self.manager()
        rom.write(LIMITS[0], struct.pack("<I", 1319))
        with self.assertRaisesRegex(RomError, "inconsistent"):
            manager.apply(120)
        rom.undo()
        at = EVIDENCE[0][0]
        rom.authorize(at, at + 2, "TEST-ONLY instruction corruption")
        rom.write(at, bytes(2))
        self.assertTrue(manager.validate())
        with self.assertRaisesRegex(RomError, "instructions"):
            manager.apply(120)

    @unittest.skipUnless(unicorn is not None, "Optional Unicorn required")
    def test_real_thumb_sanitizer_and_reverse_lookup_boundaries(self):
        rom, manager = self.manager()
        machine = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        machine.mem_map(GBA_BASE, len(rom.source))
        machine.mem_map(0x02000000, 0x40000)
        machine.mem_map(0x03000000, 0x8000)
        machine.mem_write(0x02020000, struct.pack("<1320H", *range(1, 1321)))

        def call(at, value):
            machine.reg_write(arm_const.UC_ARM_REG_R0, value)
            machine.reg_write(arm_const.UC_ARM_REG_SP, 0x03007F00)
            machine.reg_write(arm_const.UC_ARM_REG_LR, 0x02000001)
            machine.emu_start(GBA_BASE + at + 1, 0x02000000, count=100000)
            return machine.reg_read(arm_const.UC_ARM_REG_R0)

        for count, maximum in ((1, 1200), (2, 1201), (120, 1319)):
            manager.apply(count)
            machine.mem_write(GBA_BASE, rom.data)
            machine.mem_write(GBA_BASE + 0x6D448, struct.pack("<I", 0x02020000))
            for value in (1200, 1201, 1319, 1320):
                expected = value if value <= maximum else 0
                with self.subTest(count=count, species=value):
                    self.assertEqual(call(0xDE84C, value), expected)
                    self.assertEqual(call(0x1257EE8, value), expected)


if __name__ == "__main__":
    unittest.main()
