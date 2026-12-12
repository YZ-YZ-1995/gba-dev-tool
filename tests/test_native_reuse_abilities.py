"""Execute the new abilities through the actual native shared callers."""
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from gba_tool import native_reuse_abilities as effect
from gba_tool.project import Project
from gba_tool.rom import RomImage, RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
from support import rom_fixture
from support.ability_cpu import ability_cpu, run_script

if unicorn is not None:
    from unicorn import arm_const as ac

SOURCE_BASE = verified_rom_path()
SUPPLIED_ROM = os.environ.get('UE56_REUSE_ROM')


@unittest.skipUnless(unicorn is not None and (SOURCE_BASE or SUPPLIED_ROM), 'ROM and Unicorn required')
class NativeReuseAbilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SUPPLIED_ROM:
            cls.source = Path(SUPPLIED_ROM).read_bytes()
        else:
            cls.source, _ = rom_fixture.load(SOURCE_BASE.read_bytes(), 'reuse-abilities')
        changed = bytearray(cls.source)
        payload, offsets = effect._parts()
        if os.environ.get('UE56_REUSE_INSTALLED') == '1':
            cls.base = struct.unpack_from('<I', changed, effect.HOOKS[0] + 4)[0] - 0x08000001
            assert changed[cls.base:cls.base + len(payload)] == payload
            assert changed[effect.RECORD:effect.RECORD + 2] == effect.RECORD_AFTER
            cls.patched = cls.source
            for at, off, before in zip(effect.HOOKS, offsets, effect.BEFORE):
                assert changed[at:at + 8] == effect.hook(cls.base + off)
                changed[at:at + 8] = before
            changed[effect.RECORD:effect.RECORD + 2] = effect.RECORD_BEFORE
            cls.source = bytes(changed)
        else:
            cls.base = 0x1007000
            changed[cls.base:cls.base + len(payload)] = payload
            for at, off, before in zip(effect.HOOKS, offsets, effect.BEFORE):
                assert changed[at:at + 8] == before
                changed[at:at + 8] = effect.hook(cls.base + off)
            changed[effect.RECORD:effect.RECORD + 2] = effect.RECORD_AFTER
            cls.patched = bytes(changed)

    cpu = ability_cpu

    def order(self, ability=371, *, move=45, other_move=1, speed=200, other_speed=100,
              suppressed=False, original=False, trick_room=False, other_ability=0, ignore_moves=False):
        runner, cpu, write = self.cpu(ability, original=original, suppressed=suppressed)
        write(0x0203F002, other_ability, '<H')
        for i, chosen, value in ((0, move, speed), (1, other_move, other_speed)):
            write(0x02024084 + i * 88 + 12, chosen, '<H')
            write(0x02024084 + i * 88 + 6, value, '<H')
        if trick_room:
            write(0x020300D4, 1, '<B')
        for reg, value in ((ac.UC_ARM_REG_R0, 0), (ac.UC_ARM_REG_R1, 1),
                           (ac.UC_ARM_REG_R2, int(ignore_moves))):
            cpu.reg_write(reg, value)
        runner.execute(cpu, 0x1D499C4)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_mycelium_might_uses_native_move_order_without_global_stall_identity(self):
        self.assertEqual(self.order(), 1)  # first battler goes second
        self.assertEqual(self.order(0), 0)
        self.assertEqual(self.order(move=1), self.order(0, move=1))
        self.assertEqual(self.order(suppressed=True), self.order(0))
        self.assertEqual(self.order(ignore_moves=True), self.order(0, ignore_moves=True, original=True))
        for move, other in ((45, 1), (1, 1), (182, 1), (18, 1), (45, 45)):
            for trick in (False, True):
                self.assertEqual(self.order(move=move, other_move=other, trick_room=trick),
                                 self.order(100 if move in (45, 182, 18) else 0,
                                            move=move, other_move=other, trick_room=trick, original=True))
        runner, cpu, _ = self.cpu(371)
        cpu.reg_write(ac.UC_ARM_REG_R0, 0)
        cpu.reg_write(ac.UC_ARM_REG_R1, 100)
        runner.execute(cpu, 0x1D497B8)
        self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), 0)

    def validity(self, attacker=371, *, move=45, target=26, suppressed=False, original=False, mode=1):
        runner, cpu, write = self.cpu(attacker, original=original, suppressed=suppressed)
        write(0x0203F002, target, '<H')
        write(0x020241EA, move, '<H')
        cpu.reg_write(ac.UC_ARM_REG_R0, 1)
        cpu.reg_write(ac.UC_ARM_REG_R1, mode)
        runner.execute(cpu, 0x1D45ABC)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_mycelium_status_only_uses_native_mold_breaker_filters(self):
        for target in (26, 51, 98, 230, 231, 232, 235, 347, 358):
            for move in (45, 92, 182, 1, 52):
                expected = 104 if move in (45, 92, 182) else 0
                self.assertEqual(self.validity(target=target, move=move),
                                 self.validity(expected, target=target, move=move, original=True))
        self.assertEqual(self.validity(), 0)
        self.assertEqual(self.validity(move=1), 1)
        self.assertEqual(self.validity(mode=0), 1)
        self.assertEqual(self.validity(suppressed=True), 1)

    def elevation(self, ability=385, *, flags=(0, 1), gravity=False, smack_down=False,
                  suppressed=False, attacker=0, original=False, item=0):
        runner, cpu, write = self.cpu(ability, battler=1, original=original, suppressed=suppressed)
        write(0x0203F000, attacker, '<H')
        write(0x02024084 + 88 + 0x2E, item, '<H')
        if gravity:
            write(0x020300D7, 0x10, '<B')
        if smack_down:
            write(0x02030032, 1, '<B')
        for reg, value in ((ac.UC_ARM_REG_R0, 1), (ac.UC_ARM_REG_R1, flags[0]),
                           (ac.UC_ARM_REG_R2, flags[1])):
            cpu.reg_write(reg, value)
        runner.execute(cpu, 0x1D4B33C)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_eelevate_reuses_field_levitate_and_native_grounding(self):
        for flags in ((0, 0), (0, 1), (1, 0), (1, 1)):
            for options in ({}, {'gravity': True}, {'smack_down': True}, {'suppressed': True},
                            {'attacker': 104}, {'attacker': 335}, {'attacker': 341}):
                self.assertEqual(self.elevation(flags=flags, **options),
                                 self.elevation(26, flags=flags, original=True, **options))
        self.assertEqual(self.elevation(), 4)
        self.assertEqual(self.elevation(gravity=True), 0)

    def party_elevation(self, ability=385, *, gravity=False, original=False):
        runner, cpu, write = self.cpu(0, original=original)
        mon = bytearray(100)
        struct.pack_into('<H', mon, 32, 128)
        cpu.mem_write(0x020244EC, bytes(mon))
        table = struct.unpack_from('<I', self.source, 0x1D73A50)[0]
        # Only the isolated CPU memory fixture changes this species' first ability;
        # the actual native mon reader and species-ability getter both execute.
        cpu.mem_write(table + 128 * 6, struct.pack('<H', ability))
        if gravity:
            write(0x020300D7, 0x10, '<B')
        for reg, value in ((ac.UC_ARM_REG_R0, 0x020244EC), (ac.UC_ARM_REG_R1, 0),
                           (ac.UC_ARM_REG_R2, 1)):
            cpu.reg_write(reg, value)
        runner.execute(cpu, 0x1D4B3E8)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_eelevate_reuses_party_mon_elevation_reader(self):
        for gravity in (False, True):
            self.assertEqual(self.party_elevation(gravity=gravity),
                             self.party_elevation(26, gravity=gravity, original=True))
        self.assertEqual(self.party_elevation(), 4)

    def knockout(self, ability=385, *, stats=(100, 80, 70, 60, 50), stages=None,
                 suppressed=False, original=False):
        runner, cpu, write = self.cpu(ability, original=original, suppressed=suppressed)
        for i, value in enumerate(stats):
            write(0x02024084 + 2 + i * 2, value, '<H')
        if stages:
            cpu.mem_write(0x02024084 + 0x18, bytes(stages))
        write(0x02024084 + 88 + 0x28, 0, '<H')
        write(0x020241EA, 1, '<H')
        write(0x02024214, 0x09006000)
        cpu.mem_write(0x09006000, b'\0\x3f')
        runner.execute(cpu, 0x1D67058)
        return cpu

    def test_eelevate_native_knockout_highest_stat_and_full_width_record(self):
        for stats, expected in (((100, 80, 70, 60, 50), 0x11),
                                ((10, 80, 70, 60, 50), 0x12),
                                ((10, 8, 70, 60, 50), 0x13),
                                ((10, 8, 7, 60, 50), 0x14),
                                ((10, 8, 7, 6, 50), 0x15)):
            cpu = self.knockout(stats=stats)
            self.assertEqual(cpu.mem_read(0x0202448E, 1)[0], expected)
            self.assertEqual(struct.unpack('<H', cpu.mem_read(0x0203F00A, 2))[0], 385)
            old = self.knockout(224, stats=stats, original=True)
            self.assertEqual(cpu.mem_read(0x0202448E, 1), old.mem_read(0x0202448E, 1))
            run_script(self, cpu)
            stages = bytearray(b'\x06' * 8)
            stages[expected & 15] = 7
            self.assertEqual(cpu.mem_read(0x0202409C, 8), stages)
        for stats, expected in (((100, 100, 100, 100, 100), 0x11),
                                ((10, 100, 100, 100, 100), 0x12),
                                ((10, 8, 100, 100, 100), 0x14),
                                ((10, 8, 100, 60, 100), 0x15)):
            self.assertEqual(self.knockout(stats=stats).mem_read(0x0202448E, 1)[0], expected)
        for options in ({'suppressed': True}, {'stages': (6, 12, 6, 6, 6, 6, 6, 6)}):
            cpu = self.knockout(**options)
            self.assertEqual(cpu.mem_read(0x0202448E, 1), b'\0')


@unittest.skipUnless(SOURCE_BASE, 'Verified source ROM required')
class ReuseInstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = SOURCE_BASE.read_bytes()
        source, manifest = rom_fixture.load(base, 'reuse-abilities')
        cls.project = Project(SOURCE_BASE.parent / 'reuse-abilities-in-memory-only', RomImage(base), SOURCE_BASE)
        cls.project.rom._data = bytearray(source)
        cls.project.rom._snapshot = None
        cls.project.rom.allocations = [tuple(x) for x in manifest['allocations']]
        cls.project.rom.recycled_ranges = [tuple(x) for x in manifest['recycled_ranges']]
        cls.project.adapter._sync_layout()

    def test_install_undo_redo_and_registered_payload_validation(self):
        p = self.project
        before, allocs = p.rom.data, p.rom.allocations.copy()
        result = effect.install(p)
        after = p.rom.data
        self.assertLess(result['bytes'], 1500)
        self.assertEqual(effect.validate(p), [])
        with self.assertRaisesRegex(RomError, 'already changed'):
            effect.install(p)
        p.rom.undo()
        self.assertEqual(p.rom.data, before)
        self.assertEqual(p.rom.allocations, allocs)
        p.rom.redo()
        self.assertEqual(p.rom.data, after)
        p.rom._data[result['code']] ^= 1
        p.rom._snapshot = None
        self.assertTrue(effect.validate(p))
        p.rom._data[result['code']] ^= 1
        p.rom._snapshot = None
        p.rom.undo()

    def test_late_failure_preserves_all_bytes_and_allocations(self):
        p = self.project
        before, allocs = p.rom.data, p.rom.allocations.copy()
        with patch.object(effect, 'validate', return_value=[{'message': 'injected late failure'}]):
            with self.assertRaisesRegex(RomError, 'injected late failure'):
                effect.install(p)
        self.assertEqual(p.rom.data, before)
        self.assertEqual(p.rom.allocations, allocs)


if __name__ == '__main__':
    unittest.main()
