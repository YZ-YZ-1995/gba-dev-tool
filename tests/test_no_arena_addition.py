"""Regression: additions must also work WITHOUT an approved free-space arena.

Without `approve-free`, the project activates verified source-space recovery,
which folds the constant sprite-frame pointer table and rewrites its retired
tail. The species extension used to copy those rewritten bytes into the
relocated 1201-row table and then reject them as an unsupported change.
"""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from gba_tool.rom_profiles import verified_rom_path
from gba_tool import content_config
from gba_tool.adapters import ULTIMATE_SHA256
from gba_tool.project import Project
from gba_tool.species_addition import SOURCE_COUNT, TABLES

ROOT = Path(__file__).resolve().parents[1]

BLUEPRINT = {
    "format": "gba-content-blueprint-1",
    "move": {"template": 1, "name": "无空间招式"},
    "item": {"template": 181, "name": "无空间道具"},
    "ability": {"name": "土食", "effect": "earth_eater"},
    "species": {"name": "无空间新种", "stats": [40, 61, 54, 65, 45, 45], "types": [12, 12],
                "abilities": [342, 342, 342], "level_up": [{"move": 938, "level": 1}],
                "evolutions": [], "egg_moves": []},
}


@unittest.skipUnless(verified_rom_path() is not None, "verified local ROM unavailable")
class NoArenaAdditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="gba-no-arena-")
        self.directory = Path(self.temporary.name) / "project"
        self.project = Project.create(self.source, self.directory)
        self.assertEqual(self.project.rom.free_ranges, [])

    def tearDown(self):
        self.temporary.cleanup()

    def test_species_addition_works_with_automatic_space_recovery(self):
        project = self.project
        record = project.add_species({"name": "无空间新种"})
        self.assertEqual(record["id"], 1200)
        self.assertTrue(project.space_recovery.active)
        self.assertEqual(project.space_recovery.frames.validate(), [])

        base, stride = TABLES["frames"]
        relocated = project.species_addition.offset("frames")
        expected = project.rom.source[base:base + SOURCE_COUNT * stride]
        self.assertEqual(project.rom.read(relocated, (SOURCE_COUNT + 1) * stride),
                         expected + expected[:stride])
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])

        working = bytes(project.rom.data)
        project.save()
        project = Project.open(self.directory)
        self.assertEqual(bytes(project.rom.data), working)
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])
        self.project = project
        project.rom.undo()
        self.assertEqual(bytes(project.rom.data), project.rom.source)
        self.assertEqual(project.rom.allocations, [])
        project.rom.redo()
        self.assertEqual(bytes(project.rom.data), working)

    def test_all_four_additions_work_without_approved_free_space(self):
        project = self.project
        blueprint = json.loads(json.dumps(BLUEPRINT, ensure_ascii=False))
        self.assertEqual(content_config.plan(project, blueprint)["status"], "ready")
        result = content_config.apply(project, blueprint)
        self.assertEqual(result["validation_errors"], 0)
        self.assertEqual(result["applied"], ["move", "item", "ability", "species"])
        checked = content_config.verify(project, blueprint)
        self.assertEqual(checked["status"], "pass", [c for c in checked["checks"] if c["status"] == "fail"])
        self.assertEqual(project.rom.free_ranges, [])
        self.assertTrue(project.space_recovery.active)


if __name__ == "__main__":
    unittest.main()
