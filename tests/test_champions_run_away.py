"""Run the native switch predicate with trapping and existing held-item controls."""
import struct
import unittest
from types import SimpleNamespace

from gba_tool import champions_run_away as change
from gba_tool.ability_addition import NAME_TABLE, DESCRIPTION_TABLE
from gba_tool.catalogs import CatalogManager
from gba_tool.rom import RomImage
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn

if unicorn:
    from unicorn import arm_const as ac


@unittest.skipUnless(unicorn and verified_rom_path(), 'Native ROM and Unicorn required')
class ChampionsRunAwayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path().read_bytes()
        data = bytearray(cls.source)
        near, far = 0x1f00700, 0x1001000
        payload = change.entry()
        data[far:far+len(payload)] = payload
        data[near:near+12] = change.veneer(0x08000000+far)
        data[change.HOOK:change.HOOK+4] = change._bl(change.HOOK, near)
        cls.modified = bytes(data)

    def run_switch(self, ability, *, trapped=True, held=0, suppressed=False, original=False, shadow_tag=False, battler=0):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, self.source if original else self.modified)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        def w(at, val, fmt='<I'):
            cpu.mem_write(at, struct.pack(fmt, val))
        for at, val in ((0x02024218, 0x02030000), (0x0203f014, 0x02033000),
                        (0x020244a8, 0x02031000), (0x02031008, 0x02037000),
                        (0x02031018, 0x02032000), (0x0202449c, 0x02034000),
                        (0x020244a0, 0x02036000)):
            w(at, val)
        w(0x0203f000 + 2*battler, ability, '<H')
        if trapped:
            w(0x020240d5 + 0x58*battler, 0x20, '<B')
        if suppressed:
            w(0x02030002 + 0x30*battler, 0x40, '<B')
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007d00)
        cpu.reg_write(ac.UC_ARM_REG_R0, battler)
        cpu.reg_write(ac.UC_ARM_REG_LR, 0x03007ff1)
        def intercept(c, address, _size, _ctx):
            if address == 0x09d686a4:
                c.reg_write(ac.UC_ARM_REG_R0, held)
                c.reg_write(ac.UC_ARM_REG_PC, c.reg_read(ac.UC_ARM_REG_LR))
            elif address == 0x09d45f5c and shadow_tag:
                c.reg_write(ac.UC_ARM_REG_R0, int(c.reg_read(ac.UC_ARM_REG_R2) == 23))
                c.reg_write(ac.UC_ARM_REG_PC, c.reg_read(ac.UC_ARM_REG_LR))
            elif address == 0x03007ff0:
                c.emu_stop()
        cpu.hook_add(unicorn.UC_HOOK_CODE, intercept)
        cpu.emu_start(0x09d4f2d9, 0, count=100000)
        self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), 0x03007ff0)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_trapped_switch_and_suppression(self):
        self.assertEqual(self.run_switch(50), 1)
        self.assertEqual(self.run_switch(50, original=True), 0)
        self.assertEqual(self.run_switch(0), 0)
        self.assertEqual(self.run_switch(50, suppressed=True), 0)
        self.assertEqual(self.run_switch(0, held=142), 1)
        self.assertEqual(self.run_switch(50, trapped=False), self.run_switch(0, trapped=False))
        self.assertEqual(self.run_switch(50, trapped=False, shadow_tag=True), 1)
        self.assertEqual(self.run_switch(0, trapped=False, shadow_tag=True), 2)
        self.assertEqual(self.run_switch(50, trapped=False, shadow_tag=True, suppressed=True), 2)
        self.assertEqual(self.run_switch(50, battler=1), 1)
        self.assertEqual(self.run_switch(50, battler=1, suppressed=True), 0)
        for ability in (0, 23, 42, 71, 104):
            for trapped in (False, True):
                self.assertEqual(self.run_switch(ability, trapped=trapped),
                                 self.run_switch(ability, trapped=trapped, original=True))

    def test_install_registers_separate_catalog_text_and_code(self):
        rom = RomImage(self.source)
        near = 0x1f00700
        # Test-only fixture: these intervals are not an assertion of production ownership.
        for a, b in ((change.TAIL, change.END), (near, near+128)):
            rom._data[a:b] = b'\xff' * (b-a)
        rom._snapshot = None
        rom.recycled_ranges = [(change.TAIL, change.END), (near, near+128)]
        cell = DESCRIPTION_TABLE + 4*change.ABILITY
        rom.authorize(cell, cell+4, 'test description pointer')
        project = SimpleNamespace(rom=rom, ability_addition=SimpleNamespace(
            layout={'names': NAME_TABLE, 'descriptions': DESCRIPTION_TABLE}))
        before = rom.data
        _, target, text = change.install(project)
        self.assertIn((target, target+len(change.entry())), rom.allocations)
        self.assertIn((text, text+len(change.encode_text(change.DESCRIPTION))), rom.allocations)
        catalog = SimpleNamespace(rom=rom, _source_text={('abilities', change.ABILITY): None},
            _description_at=lambda table, index, source=False: cell)
        catalog._text = lambda start: CatalogManager._text(catalog, start)
        self.assertEqual(CatalogManager._description(catalog, 'abilities', change.ABILITY)[0],
                         change.DESCRIPTION)
        self.assertEqual(change.validate(project), [])
        rom.undo()
        self.assertEqual(rom.data, before)


if __name__ == '__main__': unittest.main()
