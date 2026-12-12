import hashlib
from pathlib import Path
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'artifacts/research_lib'))
import unicorn
from unicorn import arm_const as ac

from gba_tool import greavard_night as feature
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path


class GreavardNightRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path().read_bytes()
        assert hashlib.sha256(cls.source).hexdigest() == VERIFIED_SHA256

    def execute(self, species, hour, *, patched, level=30, mode=0, held=0):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, self.source)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        cpu.mem_write(0x0806D140, struct.pack('<I', 0x09E00000))
        cpu.mem_write(0x09E00000, bytes(1320 * 40))
        cpu.mem_write(0x09E00000 + species * 40,
                      struct.pack('<BBHHH', 19, 0, 30, 1266, 0) + bytes(32))
        cpu.mem_write(0x03005CFA, bytes([hour]))
        if patched:
            cpu.mem_write(0x09D00000, feature._code(1265))
            cpu.mem_write(0x08000000 + feature.DISPATCH, struct.pack('<I', 0x09D00000))

        def hook(uc, address, size, user):
            if address == 0x03000000:
                uc.emu_stop()
                return
            value = None
            if address == 0x0806A518:
                fields = {0: 0, 11: species, 12: 0, 0x38: level}
                field = uc.reg_read(ac.UC_ARM_REG_R1)
                self.assertIn(field, fields)
                value = fields[field]
            elif address == 0x080D74DC:
                value = held
            elif address in (0x0806D070, 0x082E7BE0, 0x08069FC4, 0x0802F588):
                value = 0
            if value is not None:
                uc.reg_write(ac.UC_ARM_REG_R0, value)
                uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))

        cpu.hook_add(unicorn.UC_HOOK_CODE, hook)
        cpu.reg_write(ac.UC_ARM_REG_R0, 0x02000000)
        cpu.reg_write(ac.UC_ARM_REG_R1, mode)
        cpu.reg_write(ac.UC_ARM_REG_R2, 0)
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007F00)
        cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
        cpu.emu_start(0x0806D099, 0x0A000000, count=100000)
        self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), 0x03000000)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_every_hour_and_original_species_unchanged(self):
        for hour in range(24):
            with self.subTest(hour=hour):
                self.assertEqual(self.execute(1265, hour, patched=True),
                                 1266 if hour >= 20 or hour < 6 else 0)
                self.assertEqual(self.execute(100, hour, patched=True),
                                 self.execute(100, hour, patched=False))

    def test_native_level_mode_and_everstone_conditions_still_apply(self):
        for values in ({'level': 29}, {'mode': 2}, {'mode': 3}, {'held': 38}):
            with self.subTest(**values):
                self.assertEqual(self.execute(1265, 21, patched=True, **values), 0)
        self.assertEqual(self.execute(1265, 21, patched=True, level=31), 1266)

    def test_install_failure_rolls_back_dispatch_and_allocation(self):
        rom = RomImage(self.source)
        feature.authorize(rom)
        # A fixture allocation does not authorize this range in a real project.
        start = self.source.find(bytes([255]) * 64)
        start = (start + 3) & ~3
        rom.add_free_range(start, start + 28)
        empty = [{'method': 0, 'qualifier': 0, 'parameter': 0, 'target': 0, 'auxiliary': 0}] * 5

        class Adapter:
            id = 'ultimate-emerald-55'
            def get_record(self, kind, index):
                return {'evolutions': empty}
            def update_record(self, *args):
                raise RomError('injected failure')

        project = SimpleNamespace(rom=rom, adapter=Adapter())
        with patch.object(feature, '_identity', side_effect=lambda p, s, m, i: m[s]):
            with self.assertRaisesRegex(RomError, 'injected failure'):
                feature.install(project, {'SPECIES_GREAVARD': 1265, 'SPECIES_HOUNDSTONE': 1266})
        self.assertEqual(rom.data, self.source)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.history, [])

    def test_unknown_dispatch_is_rejected(self):
        rom = RomImage(self.source)
        feature.authorize(rom)
        rom.write(feature.DISPATCH, struct.pack('<I', 0x09D00000))
        errors = feature.validate(SimpleNamespace(rom=rom))
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]['severity'], 'error')

    def test_removed_patch_with_live_night_evolution_is_rejected(self):
        class Adapter:
            species_count = 1201
            def get_record(self, kind, index):
                if kind == 'species':
                    return {'name': '墓仔狗'}
                return {'evolutions': [{'method': 19, 'target': 1201}]}

        errors = feature.validate(SimpleNamespace(rom=RomImage(self.source), adapter=Adapter()))
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]['severity'], 'error')


if __name__ == '__main__':
    unittest.main()
