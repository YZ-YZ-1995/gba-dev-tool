"""Reused image owners accept only owned new-species allocations."""
import struct
import unittest
from types import SimpleNamespace
from gba_tool import (duplicate_back_recovery, second_back_recovery,
                      duplicate_icon_recovery, second_duplicate_icon_recovery)

class RecoveryValidationTests(unittest.TestCase):
    def test_new_assets_require_complete_allocation_and_old_assets_remain_forbidden(self):
        for mod, name, owner_kind, owners in (
            (duplicate_back_recovery, 'DuplicateBackRecovery', 'back_sprite', (883,)),
            (second_back_recovery, 'SecondBackRecovery', 'back_sprite', (881,)),
            (duplicate_icon_recovery, 'DuplicateIconRecovery', 'icon', (1091,)),
            (second_duplicate_icon_recovery, 'SecondDuplicateIconRecovery', 'icon', (1044,1045,1046))):
            with self.subTest(recovery=name):
                target=mod.VICTIM+32
                class Rom:
                    recycled_ranges=[(mod.VICTIM,mod.VICTIM+mod.SIZE)]
                    allocations=[(target,target+64)]
                    pixels=(1200,'front_sprite')
                    def pointer(self,cell):
                        if cell==(self.pixels): return target
                        if cell[0] in owners and cell[1]==owner_kind:return mod.DONOR
                        return 0x1000
                    def read(self,cell,n): return struct.pack('<I',0x08000000+self.pointer(cell))
                class Resources:
                    def _pointer_at(self,s,k):return (s,k)
                    def _asset(self,s,k):return {'size':64}
                manager=object.__new__(getattr(mod,name)); manager.rom=Rom();manager.resources=Resources()
                manager.adapter=SimpleNamespace(species_count=1201)
                self.assertEqual(manager.validate(),[])
                manager.rom.allocations=[]
                self.assertTrue(manager.validate())
                manager.rom.allocations=[(target,target+64)]
                manager.rom.pixels=(2,'front_sprite')
                self.assertTrue(manager.validate())

if __name__=='__main__': unittest.main()
