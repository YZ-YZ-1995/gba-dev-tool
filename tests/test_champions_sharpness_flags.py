import unittest
from unittest.mock import patch
from types import SimpleNamespace

from gba_tool import champions_sharpness_flags as module
from gba_tool.rom import RomError
import test_native_move_traits


class ChampionsSharpnessFlagsTests(unittest.TestCase):
    def make_project(self):
        rom, manager = test_native_move_traits.NativeMoveTraitsTests().manager()
        rom.add_free_range(0x1f80000, 0x1f81000)
        names = dict(module.ROWS)
        adapter = SimpleNamespace(get_record=lambda table, ident: {'name': names[ident]})
        return SimpleNamespace(rom=rom, native_move_traits=manager, adapter=adapter), names

    def test_reuses_list_and_preserves_original_and_repeat(self):
        project, _ = self.make_project()
        before = project.native_move_traits.layout['slicing']['members']
        with patch.object(module, 'VERIFIED_SHA256', project.rom.sha256):
            module.install(project)
            self.assertEqual(project.native_move_traits.layout['slicing']['members'],
                             before + [ident for ident, _ in module.ROWS])
            count = len(project.rom.history)
            module.install(project)
            self.assertEqual(len(project.rom.history), count)
            self.assertEqual(project.native_move_traits.validate(), [])

    def test_wrong_move_identity_leaves_rom_untouched(self):
        project, names = self.make_project()
        names[337] = 'wrong move'
        with patch.object(module, 'VERIFIED_SHA256', project.rom.sha256):
            with self.assertRaisesRegex(RomError, 'identity'):
                module.install(project)
        self.assertEqual(project.rom.data, project.rom.source)
        self.assertEqual(project.rom.allocations, [])


if __name__ == '__main__':
    unittest.main()

