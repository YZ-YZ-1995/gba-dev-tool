"""Use the actual map step and level-evolution routines for all three species."""

import os
from pathlib import Path
import unittest

from gba_tool import native_walking_evolution as walking
from gba_tool.official_rules import legacy_view
from gba_tool.project import Project
from gba_tool.rom import GBA_BASE
from gba_tool.rom_profiles import discover_latest_delivery
from native_battle_harness import unicorn


supplied_rom = os.environ.get('UE56_WALKING_ROM')
ROM = Path(supplied_rom) if supplied_rom else discover_latest_delivery()
if unicorn is not None:
    from scripts.releases.test_native_revival_blessing import call, get, put


@unittest.skipUnless(ROM is not None and ROM.is_file() and unicorn is not None,
                     'Published ROM and Unicorn required')
class NativeWalkingEvolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = Project.open(ROM.parent / 'project')
        cls.rom = cls.project.rom
        cls.before, cls.after = cls.rom.source, ROM.read_bytes()
        assert cls.rom.data == cls.after

    def cpu(self, *, original=False):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        for address, size in ((GBA_BASE, 0x2000000), (0x02000000, 0x40000),
                              (0x03000000, 0x8000), (0x04000000, 0x1000)):
            cpu.mem_map(address, size)
        cpu.mem_write(GBA_BASE, self.before if original else self.after)
        put(cpu, 0x020244A0, 0x02030000)
        put(cpu, 0x03005D8C, 0x02032000)
        put(cpu, 0x03005D90, 0x02036000)
        put(cpu, walking.AVATAR, 1, '<B')
        return cpu

    def seed(self, cpu, slot, species, *, flags=2, hp=65, progress=0, held=0):
        member = walking.PARTY + 100 * slot
        for offset, value, form in ((19, flags, '<B'), (32, species, '<H'), (34, held, '<H'),
                                    (41, 255, '<B'), (walking.STORAGE, progress, '<H'),
                                    (84, 30, '<B'), (86, hp, '<H')):
            put(cpu, member + offset, value, form)
        return member

    def step(self, cpu):
        return call(cpu, GBA_BASE + walking.STEP, 5, end=GBA_BASE + walking.STEP + 8)

    def count(self, cpu, member):
        return get(cpu, member + walking.STORAGE, '<H')

    def evolve(self, cpu, member, mode=0):
        return call(cpu, 0x0806D098, member, mode, 0)

    def test_threshold_and_modes_for_all_three_species(self):
        for species, target in walking.SPECIES.items():
            with self.subTest(species=species):
                cpu = self.cpu()
                member = self.seed(cpu, 0, species, progress=walking.PROGRESS - 1)
                self.assertEqual(self.evolve(cpu, member), 0)
                self.step(cpu)
                self.assertEqual(self.count(cpu, member), walking.PROGRESS)
                self.assertEqual(self.evolve(cpu, member), target)
                self.assertEqual(self.evolve(cpu, member, 2), 0)
                put(cpu, member + 34, 195, '<H')  # Native Everstone.
                self.assertEqual(self.evolve(cpu, member), 0)
                self.step(cpu)
                self.assertEqual(self.count(cpu, member), walking.PROGRESS)

    def test_steps_stay_with_individual_conscious_leader(self):
        cpu = self.cpu()
        self.seed(cpu, 0, 1216, flags=6)  # Egg.
        self.seed(cpu, 1, 1240, hp=0)
        member = self.seed(cpu, 2, 1247)
        other = self.seed(cpu, 3, 1247, progress=walking.PROGRESS)
        self.step(cpu)
        self.assertEqual(self.count(cpu, member), walking.TAG + 1)
        self.assertEqual(self.count(cpu, other), walking.PROGRESS)
        self.assertEqual(self.count(cpu, walking.PARTY), 0)
        self.assertEqual(self.count(cpu, walking.PARTY + 100), 0)
        self.assertEqual(self.evolve(cpu, other), 0)

        first, second = bytes(cpu.mem_read(member, 100)), bytes(cpu.mem_read(other, 100))
        cpu.mem_write(member, second)
        cpu.mem_write(other, first)
        self.assertEqual(self.evolve(cpu, member), 1248)
        self.assertEqual(self.evolve(cpu, other), 0)
        self.assertEqual(self.count(cpu, other), walking.TAG + 1)

    def test_bicycle_other_lead_and_old_counter_bits_are_unchanged(self):
        cpu = self.cpu()
        lead = self.seed(cpu, 0, 1216)
        for mode in (2, 4, 8, 16):
            put(cpu, walking.AVATAR, mode, '<B')
            self.step(cpu)
            self.assertEqual(self.count(cpu, lead), 0)
        put(cpu, walking.AVATAR, 1, '<B')
        lead = self.seed(cpu, 0, 25)
        tail = self.seed(cpu, 1, 1216)
        self.step(cpu)
        self.assertEqual(self.count(cpu, tail), 0)
        lead = self.seed(cpu, 0, 1216, progress=0xA9E1)
        self.step(cpu)
        self.assertEqual(self.count(cpu, lead), 0xA9E1)

    def test_dispatch_preserves_old_friendship_and_requires_exact_owner(self):
        control, cpu = self.cpu(original=True), self.cpu()
        for runner in (control, cpu):
            member = self.seed(runner, 0, 42)
            self.assertEqual(self.evolve(runner, member), 169)  # Golbat -> Crobat.
        with legacy_view(self.rom) as issues:
            self.assertEqual(issues, [])
            self.assertEqual(walking.validate(self.project), [])
            self.assertEqual(len(walking.approved_references(self.rom)), 2)
            address = walking._owner(self.rom)['lead'] - GBA_BASE
        original = self.rom._data[address]
        self.rom._data[address], self.rom._snapshot = original ^ 1, None
        try:
            with legacy_view(self.rom) as issues:
                self.assertEqual(issues, [])
                self.assertTrue(walking.validate(self.project))
                self.assertFalse(walking.approved_references(self.rom))
        finally:
            self.rom._data[address], self.rom._snapshot = original, None
