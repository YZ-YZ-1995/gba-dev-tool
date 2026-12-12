import contextlib
import unittest
from unittest.mock import patch

from gba_tool import dunsparce_evolution as feature, gen9
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256


class Project:
    def __init__(self):
        self.rom = self.adapter = self
        self.id = 'ultimate-emerald-55'
        self.sha256 = VERIFIED_SHA256
        self.target = next(row for row in gen9.load_pack()['species']
                           if row['source_symbol'] == 'SPECIES_DUDUNSPARCE_TWO_SEGMENT')
        self.rows = [dict.fromkeys(('method', 'qualifier', 'parameter', 'target', 'auxiliary'), 0)
                     for _ in range(5)]

    def get_record(self, table, ident):
        if table == 'species':
            return {'name': '土龙弟弟'} if ident == 206 else self.target['fields']
        if table == 'moves':
            return {'name': '强力钻'}
        if table == 'level_up':
            return {'moves': [{'move': 974, 'level': 32}]}
        return {'evolutions': self.rows}

    def update_record(self, table, ident, fields):
        self.rows = fields['evolutions'] + [dict.fromkeys(fields['evolutions'][0], 0) for _ in range(4)]

    def transaction(self, label):
        return contextlib.nullcontext()


class DunsparceEvolutionTests(unittest.TestCase):
    @patch.object(feature.gen9_evolutions, '_actual_species')
    @patch.object(feature.gen9_evolutions, '_guard')
    def test_install_and_occupied_slot_rejection(self, guard, identity):
        project = Project()
        feature.install(project)
        self.assertEqual(project.rows[0], {'method': 16, 'qualifier': 0, 'parameter': 974,
                                           'target': 1276, 'auxiliary': 0})
        previous = [row.copy() for row in project.rows]
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows, previous)


def assert_integrated_rom(data):
    assert_native_move_evolution(data, 206, 974, 1276)


def assert_native_move_evolution(data, species, required_move, target):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn import arm_const as ac
    for move, mode, held, expected in ((required_move, 0, 0, target), (0, 0, 0, 0),
                                       (required_move, 2, 0, 0), (required_move, 0, 38, 0)):
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, bytes(data))
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)

        def hook(uc, address, size, context):
            if address == 0x03000000:
                uc.emu_stop()
                return
            if address == 0x0806A518:
                field = uc.reg_read(ac.UC_ARM_REG_R1)
                values = {0: 0, 11: species, 12: 0, 0x38: 32, 0x20: 220, 0x17: 200,
                          0xD: move, 0xE: 0, 0xF: 0, 0x10: 0}
                assert field in values, field
                value = values[field]
            elif address == 0x080D74DC:
                value = held
            elif address in (0x0806D070, 0x082E7BE0, 0x08069FC4, 0x0802F588):
                value = 0
            else:
                return
            uc.reg_write(ac.UC_ARM_REG_R0, value)
            uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))

        cpu.hook_add(UC_HOOK_CODE, hook)
        for reg, value in ((ac.UC_ARM_REG_R0, 0x02000000), (ac.UC_ARM_REG_R1, mode),
                           (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_SP, 0x03007F00),
                           (ac.UC_ARM_REG_LR, 0x03000001)):
            cpu.reg_write(reg, value)
        cpu.emu_start(0x0806D099, 0x03000000, count=100000)
        assert cpu.reg_read(ac.UC_ARM_REG_PC) == 0x03000000
        assert cpu.reg_read(ac.UC_ARM_REG_R0) == expected
