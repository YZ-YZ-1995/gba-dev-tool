import json
import unittest

from gba_tool.gen9 import PACK_PATH
from scripts import build_gen9_pack


class Gen9ReproducibilityTests(unittest.TestCase):
    def test_bundled_pack_matches_verified_source_files(self):
        generated, warnings = build_gen9_pack.build()
        bundled = json.loads(PACK_PATH.read_text(encoding="utf-8"))
        self.assertEqual(warnings, [])
        self.assertEqual(bundled, generated)

    def test_existing_sharpness_is_distinct_from_new_inert_slots(self):
        pack = json.loads(PACK_PATH.read_text(encoding="utf-8"))
        sharpness = next(row for row in pack["abilities"] if row["key"] == "sharpness")
        self.assertEqual(sharpness["native_effect"], "existing_sharpness_79")
        self.assertIn("79", sharpness["notes"][0])
        self.assertEqual(sharpness["status"], "inert")
