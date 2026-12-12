"""Regression checks for persistence and transaction failure boundaries."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage


class ReviewRegressionTests(unittest.TestCase):
    def test_public_data_cannot_expose_live_mutable_storage(self):
        rom = RomImage(b"\xff" * 512)
        view = rom.data
        if isinstance(view, memoryview) and isinstance(view.obj, bytearray):
            view.obj[0] = 0
        self.assertEqual(rom.read(0, 1), b"\xff")
        self.assertEqual(rom.history, [])

    def test_failed_redo_restores_all_earlier_changes(self):
        rom = RomImage(b"\xff" * 512)
        rom.authorize(192, 194, "review fixture")
        with rom.transaction("two fields"):
            rom.write(192, b"A")
            rom.write(193, b"B")
        rom.undo()
        # Fault injection exercises redo's advertised base-mismatch error guard.
        rom._data[193] = 0
        before = bytes(rom.data)
        with self.assertRaises(RomError):
            rom.redo()
        self.assertEqual(bytes(rom.data), before)
        self.assertEqual(rom.read(192, 2), before[192:194])
        self.assertEqual(len(rom.future), 1)
        self.assertEqual(rom.history, [])

    def test_save_rejects_uncommitted_transaction(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            rom = RomImage(b"\xff" * 512)
            rom.authorize(192, 194, "review fixture")
            # Isolate generic project persistence from the game-specific adapter.
            project = Project.__new__(Project)
            project.directory = directory
            project.source_path = directory / "original.gba"
            project.rom = rom
            project.adapter = SimpleNamespace(name="review fixture")
            project.free_space_evidence = []
            project.resources = SimpleNamespace(write_regions=[])
            # save() compares the on-disk journal against this digest.
            project._journal_digest = None
            (directory / "base.gba").write_bytes(rom.source)
            project.save()
            manifest = (directory / "project.json").read_bytes()
            with rom.transaction("pending edit"):
                rom.write(192, b"A")
                with self.assertRaises(RomError):
                    project.save()
            self.assertEqual((directory / "project.json").read_bytes(), manifest)


if __name__ == "__main__":
    unittest.main()
