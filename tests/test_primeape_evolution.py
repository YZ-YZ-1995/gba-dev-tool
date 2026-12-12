import contextlib
import unittest
from unittest.mock import patch

from gba_tool import gen9, primeape_evolution as feature
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256
from test_dunsparce_evolution import assert_native_move_evolution


class Project:
    def __init__(self):
        self.rom = self.adapter = self
        self.id = 'ultimate-emerald-55'
        self.sha256 = VERIFIED_SHA256
        self.target = next(row for row in gen9.load_pack()['species']
                           if row['source_symbol'] == 'SPECIES_ANNIHILAPE')
        self.empty = [dict.fromkeys(('method', 'qualifier', 'parameter', 'target', 'auxiliary'), 0)
                      for _ in range(5)]
        self.rows = [row.copy() for row in self.empty]

    def get_record(self, table, ident):
        if table == 'species':
            return {'name': '火暴猴'} if ident == 57 else self.target['fields']
        if table == 'moves':
            return {'name': '愤怒之拳'}
        if table == 'level_up':
            return {'moves': [{'move': 976, 'level': 35}]}
        return {'evolutions': self.rows}

    def _baseline_record(self, table, ident):
        return {'evolutions': self.empty}

    def update_record(self, table, ident, fields):
        self.rows = fields['evolutions'] + [dict.fromkeys(fields['evolutions'][0], 0) for _ in range(4)]

    def transaction(self, label):
        return contextlib.nullcontext()


class PrimeapeEvolutionTests(unittest.TestCase):
    @patch.object(feature.gen9_evolutions, '_actual_species')
    @patch.object(feature.gen9_evolutions, '_guard')
    def test_install_and_occupied_slot_rejection(self, guard, identity):
        project = Project()
        feature.install(project)
        self.assertEqual(project.rows[0], {'method': 16, 'qualifier': 0, 'parameter': 976,
                                           'target': 1273, 'auxiliary': 0})
        previous = [row.copy() for row in project.rows]
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows, previous)


def assert_integrated_rom(data):
    assert_native_move_evolution(data, 57, 976, 1273)
