import unittest
import struct

from gba_tool import legacy_evolution_moves as feature
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn

if unicorn is not None:
    from unicorn import arm_const as ac


class LegacyEvolutionMovesTest(unittest.TestCase):
    def test_pinned_evidence(self):
        feature._evidence()

    @unittest.skipUnless(unicorn is not None and verified_rom_path(), 'Unicorn and verified ROM required')
    def test_native_reminder_and_level_up_accept_move_ids(self):
        rom = verified_rom_path().read_bytes()
        table = struct.unpack_from('<I', rom, 0x1D6A978)[0]
        for ident, _, _, move, _, _, level in feature.ROWS:
            for known in (False, True):
                cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
                cpu.mem_map(0x08000000, 0x2000000)
                cpu.mem_write(0x08000000, rom)
                cpu.mem_map(0x02000000, 0x40000)
                cpu.mem_map(0x03000000, 0x8000)
                cpu.mem_write(0x02000120, struct.pack('<H', ident))
                cpu.mem_write(0x0200012C, struct.pack('<4H', move if known else 0, 0, 0, 0))
                cpu.mem_write(table + ident * 4, struct.pack('<I', 0x02002000))
                cpu.mem_write(0x02002000, struct.pack('<HBHB', 428, level, move, level) + b'\0\0\xff')
                offered = []

                def hook(uc, address, size, context):
                    if address == 0x09D380A4:
                        value = level
                    elif address == 0x09D6A9D8:
                        value = uc.reg_read(ac.UC_ARM_REG_R1)
                        offered.append(value)
                    elif address == 0x09D6A77C:
                        value = 0
                    elif address == 0x03000000:
                        uc.emu_stop()
                        return
                    else:
                        return
                    uc.reg_write(ac.UC_ARM_REG_R0, value)
                    uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))

                cpu.hook_add(unicorn.UC_HOOK_CODE, hook)

                def call(address, argument):
                    cpu.reg_write(ac.UC_ARM_REG_R0, 0x02000100)
                    cpu.reg_write(ac.UC_ARM_REG_R1, argument)
                    cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007E00)
                    cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
                    cpu.emu_start(address | 1, 0x03000002, count=100000)
                    return cpu.reg_read(ac.UC_ARM_REG_R0)

                count = call(0x09D6A8E2, 0x02001000)
                actual = list(struct.unpack('<' + str(count) + 'H', cpu.mem_read(0x02001000, 2 * count)))
                self.assertEqual(actual, [428] if known else [428, move])
                if not known:
                    for first in (1, 0, 0):
                        call(0x09D6A810, first)
                    self.assertEqual(offered, [428, move])


if __name__ == '__main__':
    unittest.main()
