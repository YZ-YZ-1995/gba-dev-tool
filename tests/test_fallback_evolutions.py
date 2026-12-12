import contextlib
import unittest
from unittest.mock import patch

from gba_tool import fallback_evolutions as feature, gen9
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256


class Project:
    def __init__(self):
        self.rom = self.adapter = self
        self.id, self.sha256 = 'ultimate-emerald-55', VERIFIED_SHA256
        pack = {row['source_symbol']: row for row in gen9.load_pack()['species']}
        self.species = {ident: {**pack[symbol]['fields'], 'name': pack[symbol]['name']}
                        for a, b, c, d, _, _ in feature.ROWS for ident, symbol in ((a, b), (c, d))}
        self.rows = {ident: [dict.fromkeys(('method', 'qualifier', 'parameter', 'target', 'auxiliary'), 0)
                             for _ in range(5)] for ident, *_ in feature.ROWS}

    def get_record(self, table, ident):
        return self.species[ident] if table == 'species' else {'evolutions': self.rows[ident]}

    def update_record(self, table, ident, fields):
        self.rows[ident] = fields['evolutions'] + [dict.fromkeys(fields['evolutions'][0], 0) for _ in range(4)]

    def transaction(self, label):
        return contextlib.nullcontext()


class FallbackEvolutionTests(unittest.TestCase):
    @patch.object(feature.gen9_evolutions, '_guard')
    def test_install_and_refuse_overwrite(self, guard):
        project = Project()
        feature.install(project)
        for ident, _, target, _, method, level in feature.ROWS:
            self.assertEqual(project.rows[ident][0], {'method': method, 'qualifier': 0,
                             'parameter': level, 'target': target, 'auxiliary': 0})
        with self.assertRaises(RomError):
            feature.install(project)

    @patch.object(feature.gen9_evolutions, '_guard')
    def test_occupied_slot_does_not_modify_other_species(self, guard):
        project = Project()
        project.rows[1218][0]['target'] = 1
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows[1209][0]['method'], 0)


def assert_integrated_rom(data):
    import unicorn
    from unicorn import arm_const as ac
    for ident, _, target, _, method, level in (*feature.ROWS, (1265, 'SPECIES_GREAVARD', 1266, 'SPECIES_HOUNDSTONE', 19, 30)):
        for actual_level, hour, mode, held_effect, expected in (
                (level - 1, 20, 0, 0, 0), (level, 20, 0, 0, target),
                (level, 20, 2, 0, 0), (level, 20, 0, 38, 0),
                (level, 17, 0, 0, 0 if method == 19 else target),
                (level, 18, 0, 0, 0 if method == 19 else target),
                (level, 19, 0, 0, 0 if method == 19 else target),
                (level, 5, 0, 0, target), (level, 6, 0, 0, 0 if method == 19 else target)):
            cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
            cpu.mem_map(0x08000000, 0x2000000)
            cpu.mem_write(0x08000000, bytes(data))
            cpu.mem_map(0x02000000, 0x40000)
            cpu.mem_map(0x03000000, 0x8000)
            cpu.mem_write(0x03005CFA, bytes([hour]))
            def hook(uc, address, size, context):
                if address == 0x03000000:
                    uc.emu_stop()
                    return
                if address == 0x0806A518:
                    value = {0: 0, 11: ident, 12: 0, 0x38: actual_level}[uc.reg_read(ac.UC_ARM_REG_R1)]
                elif address == 0x080D74DC:
                    value = held_effect
                elif address in (0x0806D070, 0x082E7BE0, 0x08069FC4, 0x0802F588):
                    value = 0
                else:
                    return
                uc.reg_write(ac.UC_ARM_REG_R0, value)
                uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))
            cpu.hook_add(unicorn.UC_HOOK_CODE, hook)
            for reg, value in ((ac.UC_ARM_REG_R0, 0x02000000), (ac.UC_ARM_REG_R1, mode),
                               (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_SP, 0x03007F00),
                               (ac.UC_ARM_REG_LR, 0x03000001)):
                cpu.reg_write(reg, value)
            cpu.emu_start(0x0806D099, 0x03000000, count=100000)
            assert cpu.reg_read(ac.UC_ARM_REG_PC) == 0x03000000
            actual = cpu.reg_read(ac.UC_ARM_REG_R0)
            assert actual == expected, (ident, actual_level, hour, mode, held_effect, actual, expected)


if __name__ == '__main__':
    unittest.main()
