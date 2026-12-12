"""Strict mirrored-reference, destination and transaction boundaries."""
import hashlib
import struct
import unittest

from gba_tool import small_art_compaction as feature
from gba_tool.rom import GBA_BASE,RomError,RomImage


class SmallArtCompactionTests(unittest.TestCase):
    def setUp(self):
        self.rom=RomImage(b'\xff'*0x2000)
        self.rom.authorize(0x100,0x200,'Synthetic native resource pointer cells')
        self.rom.add_free_range(0x500,0x900)
        self.rom.add_free_range(0x1000,0x1400)
        with self.rom.transaction('Synthetic complete image owner'):
            self.rom.allocate(64,at=0x500)
            self.rom.write(0x500,bytes(range(64)))
            self.rom.write(0x100,struct.pack('<I',0x0c000500))
        self.row={'start':0x500,'end':0x540,'target':0x1000,'cells':{0x100:0x0c000500},
                  'owners':[],'sha256':hashlib.sha256(bytes(range(64))).hexdigest()}

    def test_an_unaligned_mirror_pattern_is_never_waived(self):
        self.assertEqual(feature._closed(self.rom,{(0x500,0x540):self.row})[1],0)
        with self.rom.transaction('Unknown word inside an unrelated record'):
            self.rom.write(0x181,struct.pack('<I',0x0a000503))
        self.assertEqual(feature._closed(self.rom,{(0x500,0x540):self.row}),({},1))

    def test_existing_incoming_targets_are_removed_from_new_destination_holes(self):
        with self.rom.transaction('Existing apparent target'):
            self.rom.write(0x180,struct.pack('<I',GBA_BASE+0x1023))
        self.assertEqual(feature._clear_holes(self.rom,[(0x1000,0x1040)]),
                         [(0x1000,0x1023),(0x1024,0x1040)])

    def test_copy_remap_release_preserves_mirror_and_rolls_back_late_failure(self):
        before=self.rom.data;allocations=self.rom.allocations.copy()
        groups=[{'moves':[self.row]}]
        with self.assertRaisesRegex(RomError,'late verification'):
            with self.rom.transaction('Synthetic late failure'):
                feature._move(self.rom,groups)
                self.assertEqual(self.rom.read(0x100,4),struct.pack('<I',0x0c001000))
                raise RomError('late verification')
        self.assertEqual((self.rom.data,self.rom.allocations),(before,allocations))
        with self.rom.transaction('Synthetic successful image move'):
            feature._move(self.rom,groups)
        self.assertEqual(self.rom.read(0x1000,64),bytes(range(64)))
        self.assertEqual(self.rom.read(0x500,64),b'\xff'*64)
        self.rom.undo()
        self.assertEqual((self.rom.data,self.rom.allocations),(before,allocations))

    def test_a_component_cannot_land_inside_itself(self):
        group={'start':0x500,'end':0x900,'assets':[self.row],'bytes':64}
        self.assertEqual(feature._place([group],[(0x600,0x700)]),[])
        selected=feature._place([group],[(0x600,0x700),(0x1000,0x1100)])
        self.assertEqual(selected[0]['moves'][0]['target'],0x1000)


if __name__=='__main__':unittest.main()
