import unittest
from copy import deepcopy

from gba_tool import champions_remaining_move_values as feature
from gba_tool.rom import RomError
from test_champions_move_balance import Project


class ChampionsRemainingMoveValuesTests(unittest.TestCase):
    def project(self, rows=feature.ROWS):
        project = Project()
        project.rows = {}
        for ident, name, field, before, _ in rows:
            project.rows.setdefault(ident, {'name': name, 'untouched': ident})[field] = before
        return project

    def test_updates_only_pinned_values(self):
        project = self.project()
        self.assertEqual(feature.install(project), 3)
        for ident, _, field, _, after in feature.ROWS:
            self.assertEqual(project.rows[ident][field], after)
            self.assertEqual(project.rows[ident]['untouched'], ident)

    def test_refuses_modified_record_without_writes(self):
        project = self.project()
        project.rows[762]['type'] = 1
        before = deepcopy(project.rows)
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows, before)

    def test_december_batch_updates_both_rock_slide_fields(self):
        project = self.project(feature.DECEMBER_ROWS)
        self.assertEqual(feature.install_december(project), 6)
        self.assertEqual(project.rows[157], {'name': '岩崩', 'accuracy': 95, 'chance': 20, 'untouched': 157})
        for ident in (103, 211, 319, 524):
            self.assertEqual(project.rows[ident]['accuracy'], 100)
