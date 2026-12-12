from copy import deepcopy
import unittest

from gba_tool import champions_additional_balance as feature
from gba_tool.rom import RomError
from test_champions_move_balance import Project


class ChampionsAdditionalBalanceTests(unittest.TestCase):
    def project(self):
        project = Project()
        project.rows = {}
        for ident, name, field, before, _ in feature.ROWS:
            project.rows.setdefault(ident, {'name': name, 'untouched': ident})[field] = before
        return project

    def test_values_preserve_other_fields(self):
        project = self.project()
        self.assertEqual(feature.install(project), len(feature.ROWS))
        for ident, _, field, _, after in feature.ROWS:
            self.assertEqual(project.rows[ident][field], after)
            self.assertEqual(project.rows[ident]['untouched'], ident)

    def test_changed_record_is_rejected_before_any_write(self):
        project = self.project()
        project.rows[544]['accuracy'] = 70
        before = deepcopy(project.rows)
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows, before)


if __name__ == '__main__':
    unittest.main()
