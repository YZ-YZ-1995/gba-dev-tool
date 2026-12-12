"""Execute the real hit, entry and multi-stat script paths for both additions."""
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, native_stat_abilities as effect
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path


@unittest.skipUnless(verified_rom_path() is not None, 'Verified source ROM required')
class StatAbilityInstallTests(unittest.TestCase):
    def test_atomic_install_validation_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            for ident, name in ((346, '愤怒甲壳'), (368, '同台共演')):
                project.adapter.update_record('abilities', ident, {'name': name})
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(effect, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    effect.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            report = effect.install(project)
            self.assertLess(report['bytes'], 600)
            self.assertEqual(effect.validate(project), [])
            after = project.rom.data
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            at = report['code']
            with project.rom.transaction('Test mutation'):
                project.rom.write(at, bytes([project.rom.read(at, 1)[0] ^ 1]))
            self.assertTrue(effect.validate(project))


if __name__ == '__main__':
    unittest.main()
