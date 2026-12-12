"""Independent real-ROM boundary review; the arena is a disposable test fixture."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import ULTIMATE_SHA256
from gba_tool.project import Project


class ExtensionReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path()
        if cls.source is None:
            raise unittest.SkipTest("Verified local ROM is not distributed")

    def test_new_move_edits_preserve_verified_effect_and_damage_constraints(self):
        with tempfile.TemporaryDirectory(prefix="gba-review-") as temporary:
            project = Project.create(self.source, Path(temporary) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY allocation fixture; does not establish gameplay safety")
            project.add_move(1, {"name": "复查招式"})
            baseline, history = project.rom.data, len(project.rom.history)
            for fields in ({"effect": 1}, {"chance": 10}, {"target": 4}, {"category": 2},
                           {"power": 0}, {"pp": 0}, {"name": ""}):
                with self.subTest(fields=fields):
                    with self.assertRaises(ValueError):
                        project.adapter.update_record("moves", 938, fields)
                    self.assertEqual(project.rom.data, baseline)
                    self.assertEqual(len(project.rom.history), history)
