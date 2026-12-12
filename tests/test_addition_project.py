"""Real-ROM integration in disposable projects, never the user's default project.

The explicitly approved tail range is a test-only arena fixture. Its FF bytes
exercise allocation and journal replay; this test does not establish that the
range is safe for gameplay, an emulator, or hardware. No output is distributable.
"""

import hashlib
from pathlib import Path
import tempfile
import unittest

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import ULTIMATE_SHA256
from gba_tool.patches import apply_bps
from gba_tool.project import Project
from gba_tool.rom import RomError


class AdditionProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path()
        if cls.source is None:
            raise unittest.SkipTest("Verified local Ultimate Emerald 5.5 ROM is unavailable")

    def test_combined_additions_links_journal_build_and_bps(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            project = Project.create(self.source, directory / "test-only-project")
            source_bytes = project.rom.source
            arena_start, arena_end = 0x1F80000, 0x2000000
            self.assertEqual(source_bytes[arena_start:arena_end], b"\xff" * (arena_end - arena_start))
            project.approve_free(
                arena_start, arena_end,
                "TEST-ONLY arena fixture for allocation and journal replay; "
                "FF bytes do not prove gameplay safety; never use this as production evidence",
            )
            template_species = project.adapter.get_record("species", 1)
            template_levels = project.adapter.get_record("level_up", 1)
            template_picture = project.resources.preview_image(1, "front_sprite")
            template_cry = project.cries.read(1)["cry_id"]

            move = project.add_move(1, {"name": "测试招式", "description": "测试用招式。", "power": 45})
            item = project.add_item(181, {"name": "训练装置", "description": "训练用道具。"})
            ability = project.add_ability({"name": "土食"})
            species = project.add_species({"name": "测试新种"})
            self.assertEqual((move["id"], item["id"], ability["id"], species["id"]), (938, 800, 342, 1200))
            self.assertEqual(len(project.rom.history), 4)
            self.assertEqual((project.adapter.move_count, project.adapter.species_count, project.adapter.ability_count),
                             (939, 1201, 343))

            # These actual catalogs supply the GUI's name selections; resolve the
            # chosen names to IDs before linking the new species' independent row.
            item_choices = {row["name"]: row["id"] for row in project.adapter.records("items")}
            move_choices = {row["name"]: row["id"] for row in project.adapter.records("moves")}
            species_choices = {row["name"]: row["id"] for row in project.adapter.records("species")}
            ability_choices = {row["name"]: row["id"] for row in project.adapter.records("abilities")}
            self.assertEqual(ability_choices["土食"], 342)
            self.assertEqual((item_choices["训练装置"], move_choices["测试招式"], species_choices["测试新种"]),
                             (800, 938, 1200))
            before_links = bytes(project.rom.data)
            tm = project.adapter.get_record("tm", 1200)["compatible"]
            tutor = project.adapter.get_record("tutor", 1200)["compatible"]
            tm[0] = tutor[0] = True
            levels = [{"move": move_choices["测试招式"], "level": 5}]
            with project.rom.transaction("Link test-only species to named move, ability and item"):
                project.adapter.update_record("species", 1200, {"abilities": [ability["id"]] * 3,
                                                                  "items": [item_choices["训练装置"]] * 2})
                project.adapter.update_record("level_up", 1200, {"moves": levels})
                project.adapter.update_record("egg", 1200, {"moves": [938]})
                project.adapter.update_record("tm_moves", 0, {"move": 938})
                project.adapter.update_record("tutor_moves", 0, {"move": 938})
                project.adapter.update_record("tm", 1200, {"compatible": tm})
                project.adapter.update_record("tutor", 1200, {"compatible": tutor})
            self.assertEqual(len(project.rom.history), 5)
            self.assertEqual(project.adapter.get_record("level_up", 1200)["moves"], levels)
            self.assertEqual(project.adapter.get_record("egg", 1200)["moves"], [938])
            self.assertEqual(project.adapter.get_record("species", 1), template_species)
            self.assertEqual(project.adapter.get_record("level_up", 1), template_levels)
            self.assertEqual(project.resources.preview_image(1200, "front_sprite"), template_picture)
            self.assertEqual(project.cries.read(1200)["cry_id"], template_cry)
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
            expected = bytes(project.rom.data)
            project.save()

            project = Project.open(project.directory)
            self.assertEqual(bytes(project.rom.data), expected)
            self.assertEqual(project.adapter.get_record("species", 1200)["items"], [800, 800])
            self.assertEqual(project.adapter.get_record("species", 1200)["abilities"], [342, 342, 342])
            self.assertEqual(project.adapter.get_record("egg", 1200)["moves"], [938])
            project.rom.undo()
            self.assertEqual(bytes(project.rom.data), before_links)
            project.rom.redo()
            self.assertEqual(bytes(project.rom.data), expected)
            for _ in range(5):
                project.rom.undo()
            self.assertEqual(bytes(project.rom.data), source_bytes)
            self.assertEqual(project.rom.allocations, [])
            self.assertTrue(project.move_addition.can_add)
            self.assertTrue(project.item_addition.can_add)
            self.assertTrue(project.species_addition.can_add)
            self.assertTrue(project.ability_addition.can_add)
            project.save()

            project = Project.open(project.directory)
            self.assertEqual(bytes(project.rom.data), source_bytes)
            self.assertEqual(len(project.rom.future), 5)
            for _ in range(5):
                project.rom.redo()
            self.assertEqual(bytes(project.rom.data), expected)
            self.assertEqual(project.adapter.get_record("level_up", 1200)["moves"], levels)
            self.assertEqual(project.adapter.get_record("egg", 1200)["moves"], [938])
            output = project.build(directory / "test-only-built.gba")
            self.assertEqual(output.read_bytes(), expected)
            self.assertTrue(Path(str(output) + ".build.json").exists())
            patch = project.create_patch(directory / "test-only-changes.bps")
            self.assertEqual(apply_bps(source_bytes, patch.read_bytes()), expected)
            self.assertEqual((project.directory / "base.gba").read_bytes(), source_bytes)

            fresh = Project.create(self.source, directory / "test-only-patch-replay")
            with self.assertRaises(RomError):
                fresh.apply_patch(patch)
            self.assertEqual(bytes(fresh.rom.data), source_bytes)
            self.assertEqual(fresh.rom.allocations, [])
            self.assertEqual(fresh.rom.history, [])
            fresh.approve_free(arena_start, arena_end, project.free_space_evidence[0]["evidence"])
            fresh.apply_patch(patch)
            self.assertEqual(bytes(fresh.rom.data), expected)
            self.assertEqual(len(fresh.rom.history), 1)
            self.assertEqual(fresh.adapter.get_record("species", 1200)["abilities"], [342, 342, 342])
            self.assertEqual(fresh.adapter.get_record("egg", 1200)["moves"], [938])
            self.assertEqual(fresh.adapter.get_record("moves", 938)["name"], "测试招式")
            self.assertEqual(fresh.adapter.get_record("items", 800)["name"], "训练装置")
            self.assertEqual(fresh.adapter.get_record("abilities", 342)["name"], "土食")
            self.assertEqual([issue for issue in fresh.validate() if issue["severity"] == "error"], [])
            fresh.save()
            fresh = Project.open(fresh.directory)
            self.assertEqual(bytes(fresh.rom.data), expected)
            fresh.rom.undo()
            self.assertEqual(bytes(fresh.rom.data), source_bytes)
            self.assertEqual(fresh.rom.allocations, [])
            self.assertEqual(len(fresh.rom.future), 1)
            fresh.rom.redo()
            self.assertEqual(bytes(fresh.rom.data), expected)
            self.assertEqual(fresh.adapter.get_record("egg", 1200)["moves"], [938])
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), ULTIMATE_SHA256)


if __name__ == "__main__":
    unittest.main()
