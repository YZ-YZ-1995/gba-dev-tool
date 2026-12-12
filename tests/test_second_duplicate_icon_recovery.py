"""Three shared icon references must be moved together."""
from pathlib import Path
import tempfile
import unittest
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.second_duplicate_icon_recovery import VICTIM, DONOR

class SecondDuplicateIconRecoveryTest(unittest.TestCase):
    def test_three_references_and_unknown_alias(self):
        source=verified_rom_path()
        if source is None:self.skipTest('Verified source unavailable')
        with tempfile.TemporaryDirectory(prefix='second-icon-test-') as temp:
            p=Project.create(source,Path(temp)/'project');rom=p.rom
            m=p.space_recovery.second_duplicate_icon
            with rom.transaction('Prepare existing three aliases'):
                for species in (1045,1046):
                    rom.write_pointer(p.resources._pointer_at(species,'icon'),VICTIM)
            before_assets=[p.resources._asset(i,'icon')['decoded'] for i in (1044,1045,1046)]
            rom.write_pointer(p.resources._pointer_at(1043,'icon'),VICTIM)
            before=rom.data
            with self.assertRaisesRegex(RomError,'unreviewed live reference'):m.apply()
            self.assertEqual(rom.data,before)
            rom.undo();before=rom.data
            m.apply();self.assertTrue(m.active)
            self.assertEqual([rom.pointer(p.resources._pointer_at(i,'icon')) for i in (1044,1045,1046)],[DONOR]*3)
            self.assertEqual([p.resources._asset(i,'icon')['decoded'] for i in (1044,1045,1046)],before_assets)
            self.assertFalse([x for x in p.validate() if x['severity']=='error'])
            rom.undo();self.assertEqual(rom.data,before);self.assertFalse(m.active)
            rom.redo();self.assertTrue(m.active)
            self.assertFalse([x for x in p.validate() if x['severity']=='error'])

if __name__=='__main__':unittest.main()
