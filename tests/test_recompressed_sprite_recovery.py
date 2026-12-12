import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.project import Project
from gba_tool.recompressed_sprite_recovery import RecompressedSpriteRecovery, START, TAIL, END, SPECIES
from gba_tool.rom import RomError, RomImage

SOURCE = Path(__file__).resolve().parents[1] / 'workspace/default/base.gba'


@unittest.skipUnless(SOURCE.exists(), 'verified source ROM not available')
class RecompressedSpriteRecoveryTests(unittest.TestCase):
    def test_unclassified_mirror_reference_blocks_mutation(self):
        with TemporaryDirectory() as temporary:
            project = Project(temporary, RomImage.from_file(SOURCE), SOURCE)
            recovery = RecompressedSpriteRecovery(project.rom, project.adapter, project.resources,
                                                   project.space_recovery._authorize)
            before = project.rom.read(START, END - START)
            self.assertEqual(recovery.prepare()['bytes'], 257)
            with self.assertRaisesRegex(RomError, 'unclassified ROM mirror reference'):
                recovery.apply()
            self.assertFalse(recovery.active)
            self.assertEqual(project.rom.read(START, END - START), before)



if __name__ == '__main__':
    unittest.main()

