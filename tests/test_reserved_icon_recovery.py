"""Reserved icon relocation preserves the three original pointer offsets."""
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from gba_tool.project import Project
from gba_tool.reserved_icon_recovery import DONOR, REFERENCES, SIZE, VICTIM, ReservedIconRecovery
from gba_tool.resources import _decode_lz77, lz77_compress
from gba_tool.rom import GBA_BASE, RomError
from gba_tool.rom_profiles import verified_rom_path


class ReservedIconRecoveryTest(unittest.TestCase):
    def test_reused_space_requires_a_complete_new_compressed_asset(self):
        encoded = lz77_compress(bytes(2048))
        _, size = _decode_lz77(encoded, 0x10000, allow_overrun=True)
        target = VICTIM + 4
        class FakeRom:
            recycled_ranges = [(VICTIM, VICTIM + SIZE)]
            allocations = [(target, target + size)]
            cells = {('front_sprite', 1200): GBA_BASE + target}
            def read(self, cell, length):
                return struct.pack('<I', self.cells.get(cell, GBA_BASE + VICTIM - 0x20000))
            def pointer(self, cell):
                value = self.cells.get(cell, GBA_BASE + VICTIM - 0x20000)
                if not GBA_BASE <= value < GBA_BASE + 0x2000000:
                    raise RomError('invalid pointer')
                return value - GBA_BASE
        class FakeResources:
            def _pointer_at(self, species, kind):
                return kind, species
            def _asset(self, species, kind):
                _, consumed = _decode_lz77(encoded, 0x10000, allow_overrun=True)
                return {'size': consumed}
        rom = FakeRom()
        recovery = object.__new__(ReservedIconRecovery)
        recovery.rom, recovery.resources = rom, FakeResources()
        recovery.adapter = SimpleNamespace(species_count=1201)
        recovery.relocated = lambda kind, species: True
        self.assertEqual(recovery.validate(), [])
        for allocation in ([], [(target, target + size - 1)],
                           [(target - 4, target + size)], [(target, VICTIM + SIZE + 1)]):
            rom.allocations = allocation
            self.assertTrue(recovery.validate())
        rom.allocations = [(target, target + size)]
        rom.cells[('front_sprite', 1)] = GBA_BASE + target
        self.assertTrue(recovery.validate())
        rom.cells[('front_sprite', 1)] = 0
        with self.assertRaises(RomError):
            recovery.validate()

    def test_preserves_references_and_rejects_aliases(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest('Verified source unavailable')
        with tempfile.TemporaryDirectory(prefix='reserved-icon-test-') as temp:
            project = Project.create(source, Path(temp) / 'project')
            rom, recovery = project.rom, project.space_recovery.reserved_icon
            old = rom.read(VICTIM, SIZE)
            icon = project.resources._asset(0, 'icon')['decoded']
            alias = project.resources._pointer_at(1090, 'icon')
            rom.write_pointer(alias, VICTIM)
            with self.assertRaisesRegex(RomError, 'unreviewed live reference'):
                recovery.apply()
            self.assertFalse(recovery.active)
            rom.undo()
            recovery.apply()
            for kind, species, delta in REFERENCES:
                target = rom.pointer(project.resources._pointer_at(species, kind))
                self.assertEqual(target, DONOR + delta)
                self.assertEqual(rom.read(target, SIZE - delta), old[delta:])
            self.assertEqual(project.resources._asset(0, 'icon')['decoded'], icon)
            self.assertFalse([x for x in project.validate() if x['severity'] == 'error'])
            rom.write(project.resources._pointer_at(0, 'icon'), bytes(4))
            self.assertTrue(recovery.validate())
            self.assertTrue([x for x in project.resources.validate() if x['severity'] == 'error'])


if __name__ == '__main__':
    unittest.main()
