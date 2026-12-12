"""Check localized ability aliases against pinned names and the verified ROM."""

import csv
import hashlib
import json
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from gba_tool.adapters import detect_adapter
from gba_tool import gen9
from gba_tool.project import Project
from gba_tool.rom import RomImage
from gba_tool.rom_profiles import verified_rom_path


class AbilityAliasEvidenceTests(unittest.TestCase):
    def test_existing_sharpness_and_a_new_named_slot_are_distinct(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("verified ROM is not available")
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(source, directory)
            existing = gen9.plan(project, {"abilities": ["sharpness"]})["entries"][0]
            self.assertEqual((existing["action"], existing["target_id"]), ("exists", 79))
            self.assertTrue(existing["native_execution_verified"])
            self.assertFalse(existing["inert"])
            plan = gen9.plan(project, {"abilities": ["earth_eater", {"key": "sharpness", "name": "新锋锐"}]})
            new = plan["entries"][1]
            self.assertEqual((new["action"], new["target_id"]), ("add", 343))
            self.assertTrue(new["inert"])

    def test_aliases_and_native_order_match_their_sources(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("verified ROM is not available")
        root = Path(__file__).resolve().parents[1]
        evidence = json.loads((root / "artifacts/ue56-ability-aliases.json").read_text(encoding="utf-8"))
        base = root / "references/ue56-pokeapi"
        for name, expected in evidence["source_sha256"].items():
            self.assertEqual(hashlib.sha256((base / name).read_bytes()).hexdigest(), expected)
            pinned = base / name.replace(".csv", "-pinned.csv")
            self.assertEqual(hashlib.sha256(pinned.read_bytes()).hexdigest(), expected)
        with (base / "abilities.csv").open(encoding="utf-8", newline="") as stream:
            slugs = {int(row["id"]): row["identifier"].replace("-", "_")
                     for row in csv.DictReader(stream)}
        names = defaultdict(set)
        simplified = {}
        with (base / "ability_names.csv").open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["local_language_id"] in ("4", "12"):
                    names[slugs[int(row["ability_id"])]].add(row["name"])
                if row["local_language_id"] == "12":
                    simplified[int(row["ability_id"])] = row["name"]
        records = detect_adapter(RomImage.from_file(source)).records("abilities")
        by_name = defaultdict(list)
        for row in records:
            by_name[row["name"]].append(row["id"])
        for slug, name in evidence["aliases"].items():
            self.assertIn(name, names[slug])
            self.assertEqual(by_name[name], [evidence["matched_rom_ids"][slug]])
        for index in range(1, 73):
            self.assertEqual(records[index]["name"], simplified[index])
        self.assertNotEqual(records[73]["name"], simplified[73])


if __name__ == "__main__":
    unittest.main()
