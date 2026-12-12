import unittest
from types import SimpleNamespace
from unittest.mock import patch

from gba_tool import champions_remaining_traits as module
from gba_tool.rom import RomError
import test_native_move_traits


class ChampionsRemainingTraitsTests(unittest.TestCase):
    def make_project(self):
        rom, manager = test_native_move_traits.NativeMoveTraitsTests().manager()
        rom.add_free_range(0x1f80000, 0x1f81000)
        names = {ident: name for rows in module.ROWS.values() for ident, name in rows}
        adapter = SimpleNamespace(get_record=lambda table, ident: {'name': names[ident]})
        return SimpleNamespace(rom=rom, native_move_traits=manager, adapter=adapter), names

    def test_both_lists_preserve_existing_members_and_are_idempotent(self):
        project, _ = self.make_project()
        before = project.native_move_traits.layout
        with patch.object(module, 'VERIFIED_SHA256', project.rom.sha256):
            module.install(project)
            after = project.native_move_traits.layout
            for kind, rows in module.ROWS.items():
                self.assertEqual(after[kind]['members'], before[kind]['members'] +
                                 [ident for ident, _ in rows])
            count = len(project.rom.history)
            module.install(project)
            self.assertEqual(len(project.rom.history), count)
            self.assertEqual(project.native_move_traits.validate(), [])

    def test_wrong_name_leaves_rom_unchanged(self):
        project, names = self.make_project()
        names[979] = 'wrong move'
        with patch.object(module, 'VERIFIED_SHA256', project.rom.sha256):
            with self.assertRaisesRegex(RomError, 'identity'):
                module.install(project)
        self.assertEqual(project.rom.data, project.rom.source)
        self.assertEqual(project.rom.allocations, [])


if __name__ == '__main__':
    unittest.main()
