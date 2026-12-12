"""Pinned geometry remains bound to all four exact imported battle assets."""
import hashlib
import json
import unittest

from gba_tool import battle_geometry as feature
from support import build_battle_geometry_data as source


class BattleGeometrySourceTests(unittest.TestCase):
    def test_all_120_values_and_asset_hashes_rebuild_from_fixed_upstream_files(self):
        rebuilt = source.build()
        raw = feature.DATA.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), feature.DATA_SHA256)
        self.assertEqual(json.loads(raw), rebuilt)
        self.assertEqual(set(feature._rows()), set(range(1200, 1320)))


if __name__ == '__main__':
    unittest.main()
