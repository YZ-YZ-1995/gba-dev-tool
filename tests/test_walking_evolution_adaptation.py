import contextlib
import unittest
from unittest.mock import patch

from gba_tool import gen9, walking_evolution_adaptation as feature
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256


class Project:
    def __init__(self):
        self.rom = self.adapter = self
        self.id = 'ultimate-emerald-55'
        self.sha256 = VERIFIED_SHA256
        pack = {row['source_symbol']: row for row in gen9.load_pack()['species']}
        self.species = {ident: {**pack[symbol]['fields'], 'name': pack[symbol]['name']}
                        for ident, symbol in [(i, s) for i, s, _, _ in feature.ROWS]
                        + [(i, s) for _, _, i, s in feature.ROWS]}
        self.rows = {ident: [{key: 0 for key in ('method', 'qualifier', 'parameter', 'target', 'auxiliary')}
                             for _ in range(5)] for ident, _, _, _ in feature.ROWS}

    def get_record(self, table, ident):
        return self.species[ident] if table == 'species' else {'evolutions': self.rows[ident]}

    def update_record(self, table, ident, fields):
        self.rows[ident] = fields['evolutions'] + [{key: 0 for key in fields['evolutions'][0]}
                                                   for _ in range(4)]

    def transaction(self, label):
        return contextlib.nullcontext()


class WalkingEvolutionTests(unittest.TestCase):
    @patch.object(feature.gen9_evolutions, '_guard')
    def test_three_friendship_rows_and_duplicate_rejection(self, guard):
        project = Project()
        feature.install(project)
        for ident, _, target, _ in feature.ROWS:
            self.assertEqual(project.rows[ident][0],
                             {'method': 1, 'qualifier': 0, 'parameter': 0, 'target': target, 'auxiliary': 0})
        with self.assertRaises(RomError):
            feature.install(project)

    @patch.object(feature.gen9_evolutions, '_guard')
    def test_occupied_slot_does_not_change_other_rows(self, guard):
        project = Project()
        project.rows[1247][0]['target'] = 1
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows[1216][0]['method'], 0)


if __name__ == '__main__':
    unittest.main()
