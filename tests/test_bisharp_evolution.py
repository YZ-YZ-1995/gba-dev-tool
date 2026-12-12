import contextlib
import struct
import unittest
from unittest.mock import patch

from gba_tool import bisharp_evolution as feature, gen9
from gba_tool.rom import RomError
from gba_tool.rom_profiles import VERIFIED_SHA256


class Project:
    def __init__(self):
        self.rom = self.adapter = self
        self.id, self.sha256 = 'ultimate-emerald-55', VERIFIED_SHA256
        self.source = bytearray(0xF50370 + 2 * 678)
        struct.pack_into('<H', self.source, 0xF50370 + 2 * 677, 625)
        self.target = next(row['fields'] for row in gen9.load_pack()['species']
                           if row['source_symbol'] == 'SPECIES_KINGAMBIT')
        self.empty = [dict.fromkeys(('method', 'qualifier', 'parameter', 'target', 'auxiliary'), 0)
                      for _ in range(5)]
        self.rows = [row.copy() for row in self.empty]

    def get_record(self, table, ident):
        if table == 'species':
            return {'name': '劈斩司令'} if ident == 678 else self.target
        return {'evolutions': self.rows}

    def _baseline_record(self, table, ident):
        return {'evolutions': self.empty}

    def update_record(self, table, ident, fields):
        self.rows = fields['evolutions'] + [row.copy() for row in self.empty[1:]]

    def transaction(self, label):
        return contextlib.nullcontext()


class BisharpEvolutionTests(unittest.TestCase):
    @patch.object(feature.gen9_evolutions, '_actual_species')
    @patch.object(feature.gen9_evolutions, '_guard')
    def test_install_and_refuse_occupied_slot(self, guard, identity):
        project = Project()
        feature.install(project)
        self.assertEqual(project.rows[0], {'method': 4, 'qualifier': 0, 'parameter': 55,
                                           'target': 1277, 'auxiliary': 0})
        previous = [row.copy() for row in project.rows]
        with self.assertRaises(RomError):
            feature.install(project)
        self.assertEqual(project.rows, previous)


def assert_integrated_rom(data):
    from gba_tool import fallback_evolutions
    from test_fallback_evolutions import assert_integrated_rom as run_native
    previous = fallback_evolutions.ROWS
    try:
        fallback_evolutions.ROWS = ((678, 'SPECIES_BISHARP', 1277, 'SPECIES_KINGAMBIT', 4, 55),)
        run_native(data)
    finally:
        fallback_evolutions.ROWS = previous
