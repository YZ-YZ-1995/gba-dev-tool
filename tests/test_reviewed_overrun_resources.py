import tempfile,unittest
from pathlib import Path
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.repacked_sprites15e78_recovery import RepackedSprites15e78Recovery, ROWS
from gba_tool.recompressed_front453_recovery import RecompressedFront453Recovery
from gba_tool.recompressed_front267_recovery import RecompressedFront267Recovery, START, TAIL

class ReviewedOverrunResourceTest(unittest.TestCase):
 def test_reviewed_resources_validate_and_other_overruns_stay_rejected(self):
  source=verified_rom_path()
  if source is None:self.skipTest('Verified source unavailable')
  with tempfile.TemporaryDirectory(prefix='ue56-overrun-reopen-') as temp:
   project=Project.create(source,Path(temp)/'project');rom=project.rom
   for typ in (RepackedSprites15e78Recovery,RecompressedFront453Recovery,RecompressedFront267Recovery):
    next(r for r in project.space_recovery.extra_recompressed_sprites if isinstance(r,typ)).apply()
   self.assertEqual([i for i in project.resources.validate() if i['severity']=='error'],[])
   other=project.resources._pointer_at(255,'front_sprite');rom.write_pointer(other,START)
   issues=[i['message'] for i in project.resources.validate() if i['severity']=='error']
   self.assertTrue(any('Species 255 front_sprite: LZ77 token exceeds' in msg for msg in issues),issues)
   rom.undo()
   row=ROWS[0];end=row[4]+row[5]-1;rom.write(end,bytes([rom.read(end,1)[0]^1]))
   issues=[i['message'] for i in project.resources.validate() if i['severity']=='error']
   self.assertTrue(any('Species 256 front_sprite:' in msg for msg in issues),issues)
   rom.undo();rom.write(TAIL-3,bytes([rom.read(TAIL-3,1)[0]^1]))
   issues=[i['message'] for i in project.resources.validate() if i['severity']=='error']
   self.assertTrue(any('Species 267 front_sprite:' in msg for msg in issues),issues)
   rom.undo();project.save();reopened=Project.open(project.directory)
   self.assertEqual([i for i in reopened.resources.validate() if i['severity']=='error'],[])
   self.assertEqual(reopened.rom.data,rom.data)
