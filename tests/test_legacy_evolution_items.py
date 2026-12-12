"""Verify the reused item-dispatch comparison retains all existing IDs."""

import struct
import unittest

from gba_tool import legacy_evolution_items as feature
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(unicorn is not None, 'Optional Unicorn required')
class LegacyEvolutionItemsTests(unittest.TestCase):
    def test_wrapper_preserves_comparison_flags(self):
        for item in (0, 812, 814, 841, 842, 843, 859, 860):
            with self.subTest(item=item):
                cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
                cpu.mem_map(0x08000000, 0x2000)
                cpu.mem_write(0x08001000, feature.WRAPPER)
                cpu.reg_write(ac.UC_ARM_REG_R1, item)
                cpu.reg_write(ac.UC_ARM_REG_LR, 0x08001101)
                cpu.emu_start(0x08001001, 0x08001100, count=40)
                self.assertEqual(bool(cpu.reg_read(ac.UC_ARM_REG_CPSR) & 0x40000000),
                                 item in (841, 842, 859))

    @unittest.skipUnless(verified_rom_path() is not None, 'Verified ROM required')
    def test_native_wild_item_rare_slot(self):
        data = bytearray(verified_rom_path().read_bytes())
        carriers = ((1141, 841), (1186, 859), (489, 812), (490, 814), (1157, 842), (176, 840))
        for species, item in carriers:
            struct.pack_into('<HH', data, 0xF186E0 + species * 28 + 12, 0, item)
        for species, item in carriers:
            for roll, expected in ((44, []), (94, [0]), (95, [item]), (99, [item])):
                with self.subTest(species=species, roll=roll):
                    cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
                    cpu.mem_map(0x08000000, 0x2000000)
                    cpu.mem_write(0x08000000, bytes(data))
                    cpu.mem_map(0x02000000, 0x40000)
                    cpu.mem_map(0x03000000, 0x8000)
                    written = []

                    def hook(machine, address, size, context):
                        if address == 0x0806F5CC:
                            value = 0
                        elif address == 0x082E7BE0:
                            value = roll
                        elif address == 0x0806A518:
                            value = {11: species, 6: 1}[machine.reg_read(ac.UC_ARM_REG_R1)]
                        elif address == 0x0806ACAC:
                            at = machine.reg_read(ac.UC_ARM_REG_R2)
                            written.append(struct.unpack('<H', machine.mem_read(at, 2))[0])
                            value = 0
                        else:
                            return
                        machine.reg_write(ac.UC_ARM_REG_R0, value)
                        machine.reg_write(ac.UC_ARM_REG_PC, machine.reg_read(ac.UC_ARM_REG_LR))

                    cpu.hook_add(unicorn.UC_HOOK_CODE, hook)
                    cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007F00)
                    cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
                    cpu.emu_start(0x0806EA69, 0x03000000, count=10000)
                    self.assertEqual(written, expected)


if __name__ == '__main__':
    unittest.main()
