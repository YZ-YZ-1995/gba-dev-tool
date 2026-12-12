import unittest
from pathlib import Path
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.repacked_sprites15e78_recovery import RepackedSprites15e78Recovery, ROWS, START, TAIL, END, _full

class RepackedSprites15e78Test(unittest.TestCase):
 def test_full_output_alias_undo_and_tampering(self):
  source=verified_rom_path()
  if source is None: self.skipTest('Verified source unavailable')
  rom=RomImage.from_file(source); project=Project(Path('artifacts/unused_repack15e78_test'),rom,source)
  rec=RepackedSprites15e78Recovery(rom,project.adapter,project.resources,project.space_recovery._authorize)
  original=[_full(project.resources._asset(row[1],row[0],source=True)['data'])[:2] for row in ROWS]
  self.assertEqual(rec.prepare()['bytes'],692)
  alias=project.resources._pointer_at(1079,'front_sprite');rom.write_pointer(alias,START+4)
  with self.assertRaisesRegex(RomError,'unreviewed live mirror reference'):rec.apply()
  rom.undo();rec.apply();self.assertTrue(rec.active)
  for row,old in zip(ROWS,original):
   self.assertEqual(_full(project.resources._asset(row[1],row[0])['data'])[:2],old)
  self.assertEqual(rom.read(TAIL,END-TAIL),b'\xff'*(END-TAIL));self.assertEqual(rec.validate(),[])
  self.assertEqual(project.space_recovery.validate(),[])
  project.space_recovery._authorize(0x6A99,0x6A9A)
  rom.write(0x6A99,bytes([rom.read(0x6A99,1)[0]^1]));self.assertTrue(rec.validate());rom.undo()
  rom.write_pointer(alias,TAIL);self.assertTrue(rec.validate());rom.undo()
  rom.undo();self.assertFalse(rec.active);rom.redo();self.assertEqual(rec.validate(),[])
