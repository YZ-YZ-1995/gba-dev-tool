"""Exercise the native Fairy held-item boost and its suppression path."""

import unittest

from gba_tool import fairy_feather
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
from test_native_gen9_moves import NativeFlowerTrickTests

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(verified_rom_path() is not None and unicorn is not None,
                     'Verified ROM and Unicorn required')
class FairyFeatherTests(unittest.TestCase):
    def test_native_power_and_item_suppression(self):
        original = verified_rom_path().read_bytes()
        for start, expected in fairy_feather.EVIDENCE:
            self.assertEqual(original[start:start + len(expected)], expected)
        data = bytearray(original)
        # A pre-existing fixture slot isolates the native effect from expansion.
        data[0xFC2C7C + 799 * 44 + 18] = fairy_feather.EFFECT
        runner = NativeFlowerTrickTests()
        runner.source = runner.modified = bytes(data)

        def power(item, move_type, suppressed=False):
            cpu, write = runner.cpu()
            write(0x02024084 + 46, item, '<H')
            write(0x03007D00, 100)
            if suppressed:
                write(0x020300D4, 0x1C0, '<H')
            for reg, value in ((ac.UC_ARM_REG_R0, 1), (ac.UC_ARM_REG_R1, move_type),
                               (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)):
                cpu.reg_write(reg, value)
            runner.execute(cpu, 0x1D5F09C)
            return cpu.reg_read(ac.UC_ARM_REG_R0)

        self.assertEqual(power(799, 23), 120)
        self.assertEqual(power(799, 10), 100)
        self.assertEqual(power(799, 23, suppressed=True), 100)
        self.assertEqual(power(585, 23), 120)
        self.assertEqual(power(215, 10), 120)


if __name__ == '__main__':
    unittest.main()
