import unittest
from contextlib import contextmanager
from copy import deepcopy

from gba_tool import champions_move_balance as feature
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256


class Project:
    def __init__(self):
        self.rows = {ident: {'name': name, field: before, 'untouched': ident}
                     for ident, name, field, before, _ in feature.ROWS}
        self.rom = self.adapter = self
        self.sha256 = VERIFIED_SHA256

    def get_record(self, table, ident):
        return self.rows[ident].copy()

    def update_record(self, table, ident, fields):
        self.rows[ident].update(fields)

    @contextmanager
    def transaction(self, label):
        before = deepcopy(self.rows)
        try:
            yield
        except Exception:
            self.rows = before
            raise


class ChampionsMoveBalanceTests(unittest.TestCase):
    def test_values_preserve_other_fields_and_reject_repeat(self):
        project = Project()
        feature.install(project)
        for ident, _, field, _, after in feature.ROWS:
            self.assertEqual(project.rows[ident][field], after)
            self.assertEqual(project.rows[ident]['untouched'], ident)
        with self.assertRaises(RomError):
            feature.install(project)

    def test_different_original_value_does_not_change_any_move(self):
        project = Project()
        project.rows[631]['pp'] = 7
        before = deepcopy(project.rows)
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows, before)


if __name__ == '__main__':
    unittest.main()
