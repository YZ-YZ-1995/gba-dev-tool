"""Validation of the Leader’s Crest evolution requirement."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from gba_tool import leaders_crest as feature


class LeadersCrestUninstalledValidationTests(unittest.TestCase):
    def test_species_growth_without_item_expansion_skips_only_an_unmarked_route(self):
        for species_count in (1200, 1278):
            for method, parameter, error in ((4, 55, False), (20, 812, False),
                                              (20, 813, True), (21, 813, True)):
                with self.subTest(species_count=species_count, method=method, parameter=parameter):
                    read = Mock(return_value={'evolutions': [dict(method=method, parameter=parameter)]})
                    project = SimpleNamespace(
                        adapter=SimpleNamespace(species_count=species_count, get_record=read),
                        item_addition=SimpleNamespace(new_id_count=0))
                    issues = feature.validate(project)
                    self.assertEqual(bool(issues), error)
                    if error:
                        self.assertIn('missing item slot 813', issues[0]['message'])
                    read.assert_called_once_with('evolutions', feature.SPECIES)


if __name__ == '__main__':
    unittest.main()
