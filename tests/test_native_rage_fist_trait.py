"""Verify Rage Fist's native Iron Fist classification against the pinned data."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import native_rage_fist_trait as rage
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
import test_native_gen9_moves as native


@unittest.skipUnless(verified_rom_path(), 'Verified source ROM required')
class RageFistTraitTests(unittest.TestCase):
    def test_reference_and_native_iron_fist(self):
        raw = Path('references/scarlet-violet/src_data_moves_info.h').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f')
        text = raw.decode('utf8')
        start = text.index('[MOVE_RAGE_FIST]')
        definition = text[start:text.index('\n    [MOVE_', start + 1)]
        self.assertIn('.punchingMove = TRUE', definition)
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free space')
            original = project.native_move_traits.layout['punching']['members']
            record = {'name': '愤怒之拳', 'power': 50, 'type': 7, 'category': 0, 'flags': 1}
            with patch.object(project.adapter, 'get_record', return_value=record):
                result = rage.install(project)
            self.assertFalse(result['hit_based_power_implemented'])
            self.assertEqual(project.native_move_traits.layout['punching']['members'], original + [976])
            if native.unicorn is not None:
                harness = native.NativeAquaCutterTests()
                harness.source, harness.modified = project.rom.source, project.rom.data
                self.assertEqual(harness.ability_power(976, ability=89, power=50), 60)
                self.assertEqual(harness.ability_power(976, ability=89, power=350), 420)
                self.assertEqual(harness.ability_power(976, ability=89, power=50, suppressed=True), 50)
                self.assertEqual(harness.ability_power(976, ability=0, power=50), 50)


if __name__ == '__main__':
    unittest.main()
