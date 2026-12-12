import struct
import unittest
from types import SimpleNamespace

from gba_tool import relocate_level1212 as relocation
from gba_tool.rom import RomError, RomImage


class RelocateLevel1212Test(unittest.TestCase):
    def test_reject_interior_mirror_and_undo(self):
        r = relocation
        data = bytearray(r.OLD + r.SIZE)
        data[r.OLD:r.OLD + r.SIZE] = bytes.fromhex(
            'ab03002100015100010a02057401086c010bc2010e4f01134400181d001c3402'
            '217c0125fd01297e022d7303310000ff')
        data[r.NEW:r.NEW + r.SIZE] = b'\xff' * r.SIZE
        data[r.CELL:r.CELL + 4] = struct.pack('<I', 0x08000000 + r.OLD)
        data[r.FALSE_SITE:r.FALSE_SITE + 8] = bytes.fromhex('478dd80908005e00')
        rom = RomImage(data)
        rom.authorize(r.CELL, r.CELL + 4, 'level pointer')
        rom.authorize(0x100, 0x104, 'test pointer')
        rom.recycled_ranges = [(r.NEW, r.NEW + r.SIZE), (r.OLD, r.OLD + r.SIZE)]
        rom.allocations = [(r.OLD, r.OLD + r.SIZE)]
        adapter = SimpleNamespace(species_offset=lambda _: r.CELL - r.SPECIES * 4)
        project = SimpleNamespace(rom=rom, adapter=adapter)
        rom.write(0x100, struct.pack('<I', 0x0A000000 + r.OLD + 1))
        with self.assertRaisesRegex(RomError, 'unreviewed'):
            r.install(project)
        rom.undo()
        r.install(project)
        self.assertEqual(r.approved_reference(rom, adapter), {r.CELL: 0x08000000 + r.NEW})
        rom.undo()
        self.assertEqual(rom.pointer(r.CELL), r.OLD)
        self.assertIn((r.OLD, r.OLD + r.SIZE), rom.allocations)
        rom.redo()
        self.assertEqual(rom.pointer(r.CELL), r.NEW)


if __name__ == '__main__':
    unittest.main()
