"""Exercise Piercing Drill via the native protection routine and battle script."""
import struct
import unittest

from gba_tool import piercing_drill
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn
from unicorn import arm_const as ac


@unittest.skipUnless(verified_rom_path() is not None and unicorn is not None, 'Verified ROM and Unicorn required')
class PiercingDrillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path().read_bytes()
        cls.patched = bytearray(cls.source)
        target = 0x1F80000
        code = piercing_drill.code()
        cls.patched[target:target + len(code)] = code
        cls.patched[piercing_drill.HOOK:piercing_drill.HOOK + 8] = piercing_drill.hook(target)

    def protect(self, ability, move, *, patched=True, suppressed=False, protected=True):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, bytes(self.patched if patched else self.source))
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        def write(at, value, fmt='<I'):
            cpu.mem_write(at, struct.pack(fmt, value))
        for at, value in ((0x02024218, 0x02030000), (0x020244A8, 0x02031000),
                          (0x0202449C, 0x02034000), (0x02031018, 0x02032000),
                          (0x03005D8C, 0x02033000)):
            write(at, value)
        write(0x0202406C, 2, '<B')
        write(0x02024077, 1, '<B')
        write(0x020240AC, 100, '<H')
        write(0x02024104, 100, '<H')
        write(0x0202420B, 0, '<B')
        write(0x0202420C, 1, '<B')
        write(0x020241EA, move, '<H')
        write(0x0203F000, ability, '<H')
        write(0x0202434C, int(protected), '<B')
        if suppressed:
            write(0x02030002, 0x40, '<B')
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
        cpu.reg_write(ac.UC_ARM_REG_LR, 0x03007FF1)
        cpu.reg_write(ac.UC_ARM_REG_R0, move)
        cpu.reg_write(ac.UC_ARM_REG_R1, 0)
        cpu.hook_add(unicorn.UC_HOOK_CODE, lambda uc, address, size, ctx: uc.emu_stop() if address == 0x03007FF0 else None)
        cpu.emu_start(0x09D48629, 0, count=30000)
        self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), 0x03007FF0)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_original_unseen_fist_path_and_u16_identity(self):
        for ability in (0, 1, 125, 229, 253, 381, 637):
            for move in (1, 7, 52, 53):
                result = self.protect(ability, move)
                expected = self.protect(229 if ability == 381 else ability, move, patched=False)
                self.assertEqual(result, expected, (ability, move))
        self.assertEqual(self.protect(381, 1), 0)
        self.assertEqual(self.protect(381, 52), 1)
        self.assertEqual(self.protect(125, 1), 1)
        self.assertEqual(self.protect(637, 1), 1)

    def test_suppressed_ability_and_unprotected_moves(self):
        for move in (1, 52):
            self.assertEqual(self.protect(381, move, suppressed=True), self.protect(0, move))
            self.assertEqual(self.protect(381, move, protected=False), self.protect(0, move, protected=False))

    def test_real_damage_script_bypasses_only_contact_protection(self):
        for ability in (229, 381):
            for move in (1, 52):
                ordinary = run_damage_script(self.patched, move, ability=ability)
                protected = run_damage_script(self.patched, move, ability=ability, protected=True)
                if move == 1:
                    self.assertEqual(protected['hp'], ordinary['hp'])
                else:
                    self.assertEqual(protected['hp'][1], 200)
        self.assertEqual(run_damage_script(self.patched, 1, ability=0, protected=True)['hp'][1], 200)


if __name__ == '__main__':
    unittest.main()


