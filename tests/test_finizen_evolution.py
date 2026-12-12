import contextlib
import unittest
from unittest.mock import patch

from gba_tool import finizen_evolution as feature, gen9
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256


class Adapter:
    id = 'ultimate-emerald-55'
    def __init__(self):
        pack = gen9.load_pack()['species']
        self.species = {ident: {**next(r['fields'] for r in pack if r['key'] == key), 'name': name}
                        for ident, key, name in ((1257, 'finizen', '波普海豚'), (1258, 'palafin', '海豚侠'))}
        self.rows = [{key: 0 for key in feature.ROW} for _ in range(5)]
    def get_record(self, kind, ident):
        return self.species[ident] if kind == 'species' else {'evolutions': self.rows}
    def update_record(self, kind, ident, fields):
        assert kind == 'evolutions' and ident == 1257
        self.rows = fields['evolutions'] + [{key: 0 for key in feature.ROW} for _ in range(4)]


class Project:
    def __init__(self):
        self.adapter = Adapter()
        self.rom = self
        self.sha256 = VERIFIED_SHA256
    def transaction(self, _):
        return contextlib.nullcontext()


class FinizenEvolutionTest(unittest.TestCase):
    @patch.object(feature.gen9_evolutions, '_guard')
    def test_install_and_refuse_overwrite(self, guard):
        project = Project()
        result = feature.install(project)
        self.assertEqual(result['adaptation'], 'multiplayer requirement omitted')
        self.assertEqual(project.adapter.rows[0], feature.ROW)
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.adapter.rows[0], feature.ROW)

    @patch.object(feature.gen9_evolutions, '_guard')
    def test_reject_different_form_or_existing_row(self, guard):
        project = Project()
        project.adapter.species[1258]['stats'][1] += 1
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.adapter.rows[0]['method'], 0)


if __name__ == '__main__':
    unittest.main()


def assert_integrated_rom(data):
    """Execute the actual integrated evolution dispatch against its own row."""
    from native_battle_harness import unicorn
    from unicorn import arm_const as ac
    assert unicorn is not None, 'Unicorn unavailable'
    for level, mode, held_effect, expected in ((37, 0, 0, 0), (38, 0, 0, 1258),
                                               (39, 0, 0, 1258), (38, 2, 0, 0),
                                               (38, 0, 38, 0)):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, bytes(data))
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        def hook(uc, address, size, _):
            if address == 0x03000000:
                uc.emu_stop()
                return
            if address == 0x0806A518:
                value = {0: 0, 11: 1257, 12: 0, 0x38: level}[uc.reg_read(ac.UC_ARM_REG_R1)]
            elif address == 0x080D74DC:
                value = held_effect
            elif address in (0x0806D070, 0x082E7BE0, 0x08069FC4, 0x0802F588):
                value = 0
            else:
                return
            uc.reg_write(ac.UC_ARM_REG_R0, value)
            uc.reg_write(ac.UC_ARM_REG_PC, uc.reg_read(ac.UC_ARM_REG_LR))
        cpu.hook_add(unicorn.UC_HOOK_CODE, hook)
        cpu.reg_write(ac.UC_ARM_REG_R0, 0x02000000)
        cpu.reg_write(ac.UC_ARM_REG_R1, mode)
        cpu.reg_write(ac.UC_ARM_REG_R2, 0)
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007F00)
        cpu.reg_write(ac.UC_ARM_REG_LR, 0x03000001)
        cpu.emu_start(0x0806D099, 0x03000000, count=100000)
        assert cpu.reg_read(ac.UC_ARM_REG_PC) == 0x03000000
        actual = cpu.reg_read(ac.UC_ARM_REG_R0)
        assert actual == expected, (level, mode, held_effect, actual, expected)


if __name__ == '__main__':
    unittest.main()

