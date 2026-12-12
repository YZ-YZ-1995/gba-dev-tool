import struct
from types import SimpleNamespace
import unittest

from gba_tool import early_encounters
from gba_tool.rom import RomImage, RomError
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.species_native_limits import SpeciesNativeLimits
from gba_tool.wild_encounters import WildEncounters
from native_battle_harness import unicorn

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(verified_rom_path(), 'verified source required')
class EarlyEncountersTest(unittest.TestCase):
    def test_private_table_preserves_shared_reference_and_old_species(self):
        source = verified_rom_path().read_bytes()
        rom = RomImage(source)
        SpeciesNativeLimits(rom).apply(120)
        free = source.rfind(b'\xff' * 64) & ~3
        rom.add_free_range(free, free + 48)
        adapter = SimpleNamespace(id='ultimate-emerald-55', rom=rom, species_count=1320)
        manager = WildEncounters(rom, adapter)
        project = SimpleNamespace(rom=rom, wild_encounters=manager)
        original = rom.read(early_encounters.PAYLOAD, 48)
        result = early_encounters.install(project)
        self.assertEqual(result['map'], [0, 17])
        self.assertEqual(rom.pointer(early_encounters.OTHER_REFERENCE), early_encounters.PAYLOAD)
        self.assertEqual(rom.read(early_encounters.PAYLOAD, 48), original)
        copied = rom.read(rom.pointer(early_encounters.INFO + 4), 48)
        old = list(struct.iter_unpack('<BBH', original))
        new = list(struct.iter_unpack('<BBH', copied))
        self.assertEqual([row[:2] for row in old], [row[:2] for row in new])
        self.assertLessEqual({row[2] for row in old}, {row[2] for row in new})
        self.assertEqual([new[slot][2] for slot, _ in early_encounters.PLACEMENTS], [1209, 1200, 1203, 1206])
        self.assertEqual(manager.validate(), [])
        if unicorn is not None:
            cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
            cpu.mem_map(0x08000000, 0x2000000)
            cpu.mem_write(0x08000000, rom.data)
            cpu.mem_map(0x02000000, 0x40000)
            cpu.mem_map(0x03000000, 0x8000)
            cpu.mem_write(0x03005D8C, struct.pack('<I', 0x02020000))
            cpu.mem_write(0x02020004, bytes((0, 17)))
            cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007F00)
            cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
            cpu.emu_start(0x080B4CF9, 0x03000000, count=10000)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), 1)
            header = 0x08E17D50 + 20
            info = struct.unpack('<I', cpu.mem_read(header + 4, 4))[0]
            table = struct.unpack('<I', cpu.mem_read(info + 4, 4))[0]
            self.assertEqual(bytes(cpu.mem_read(table, 48)), copied)
            draw = [0]
            def fixed_random(uc, address, size, data):
                if address == 0x0806F5CC:
                    uc.reg_write(ac.UC_ARM_REG_R0, draw[0])
                    uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))
            cpu.hook_add(unicorn.UC_HOOK_CODE, fixed_random)
            slots = []
            for draw[0] in range(100):
                cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007F00)
                cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
                cpu.emu_start(0x080B4AC9, 0x03000000, count=10000)
                slots.append(cpu.reg_read(ac.UC_ARM_REG_R0))
            self.assertEqual([slots.count(slot) for slot, _ in early_encounters.PLACEMENTS], [10, 5, 4, 1])
        with self.assertRaises(RomError):
            early_encounters.install(project)
        rom.undo()
        self.assertEqual(rom.pointer(early_encounters.INFO + 4), early_encounters.PAYLOAD)
        self.assertEqual(manager.validate(), [])
        rom.redo()
        self.assertEqual(manager.validate(), [])
        rom.write(rom.pointer(early_encounters.INFO + 4) + 2, b'\x01\x00')
        self.assertTrue(any('private encounter table differs' in issue['message'] for issue in manager.validate()))


if __name__ == '__main__':
    unittest.main()
