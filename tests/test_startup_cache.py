import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gba_tool.next103_mega_validation import _LegacyMegaView
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.startup_cache import ProjectOpenCache
from test_project import FixtureAdapter


class FixtureResources:
    def __init__(self, rom, adapter):
        self.rom = rom
        self.adapter = adapter
        self.write_regions = []

    def restore_write_regions(self, regions):
        self.write_regions = regions


class FixtureCries:
    def __init__(self, rom, adapter):
        self.rom = rom
        self.adapter = adapter


class StartupCacheTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.cache_directory = directory / "cache"
        self.cache_directory.mkdir()
        self.enterContext(patch("gba_tool.startup_cache.gettempdir", return_value=str(self.cache_directory)))
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": str(directory)}))
        self.enterContext(patch("gba_tool.startup_cache._tool_digest", return_value=b"\x01" * 32))
        self.enterContext(patch("gba_tool.adapters.detect_adapter", FixtureAdapter))
        self.enterContext(patch("gba_tool.resource_manager.ResourceManager", FixtureResources))
        self.enterContext(patch("gba_tool.cries.CryManager", FixtureCries))
        for module in ("native_dex_packed", "native_dex_number_format"):
            self.enterContext(patch(f"gba_tool.{module}.validate", return_value=[]))
        source = directory / "original.gba"
        source.write_bytes(b"\xff" * 512)
        self.directory = directory / "project"
        self.manifest = self.directory / "project.json"
        self.base = self.directory / "base.gba"
        project = Project.create(source, self.directory)
        project.approve_free(256, 272, "unused synthetic test space")
        with project.rom.transaction("Add test payload"):
            project.rom.allocate(4, at=256)
            project.rom.write(256, b"test")
        project.adapter.update_record("species", 1, {"hp": 90})
        project.rom.undo()
        project.save()

    def cache(self):
        return ProjectOpenCache.create(self.directory, hashlib.sha256(self.base.read_bytes()).digest(),
                                       hashlib.sha256(self.manifest.read_bytes()).digest())

    def test_warm_open_skips_validation_and_keeps_undo_redo(self):
        finish = Project._finish_open

        def with_legacy_view(project, manifest, progress):
            opened = finish(project, manifest, progress)
            project.rom._next103_legacy_view = project.rom.data, _LegacyMegaView(project.rom, ())
            return opened

        with patch.object(Project, "_finish_open", with_legacy_view):
            cold = Project.open(self.directory, use_cache=True)
        with (patch.object(Project, "_finish_open", side_effect=AssertionError("cold validation")),
              patch.object(Project, "_replay", side_effect=AssertionError("cold replay"))):
            warm = Project.open(self.directory, use_cache=True)
        self.assertFalse(hasattr(warm.rom, "_next103_legacy_view"))
        self.assertEqual(warm.rom.data, cold.rom.data)
        self.assertEqual(warm.rom.allocations, [(256, 260)])
        self.assertEqual(warm.rom.history, cold.rom.history)
        self.assertEqual(warm.rom.future, cold.rom.future)
        self.assertEqual(warm.free_space_evidence, cold.free_space_evidence)
        self.assertIs(warm.adapter.rom, warm.rom)
        warm.rom.redo()
        self.assertEqual(warm.adapter.get_record("species", 1)["hp"], 90)
        warm.rom.undo()
        warm.rom.undo()
        self.assertEqual(warm.rom.read(256, 4), b"\xff" * 4)
        self.assertEqual(warm.rom.allocations, [])

    def test_changed_manifest_or_base_invalidates_cache(self):
        original = Project.open(self.directory, use_cache=True)
        self.manifest.write_bytes(self.manifest.read_bytes() + b"\n")
        self.assertIsNone(self.cache().load())
        reopened = Project.open(self.directory, use_cache=True)
        self.assertEqual(reopened.rom.data, original.rom.data)
        self.assertNotEqual(reopened._journal_digest, original._journal_digest)

        self.base.write_bytes(b"\xff" * 511 + b"\x00")
        self.assertIsNone(self.cache().load())
        with self.assertRaisesRegex(RomError, "base backup was changed"):
            Project.open(self.directory, use_cache=True)

    @unittest.skipUnless(os.name == "nt", "Windows temp directory policy")
    def test_shared_windows_temp_is_not_used(self):
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.cache_directory / "other")}):
            self.assertIsNone(self.cache())

    def test_tool_change_invalidates_cache(self):
        Project.open(self.directory, use_cache=True)
        self.assertIsNotNone(self.cache().load())
        with patch("gba_tool.startup_cache._tool_digest", return_value=b"\x02" * 32):
            self.assertIsNone(self.cache().load())

    def test_tampered_cache_is_rejected_before_unpickling(self):
        original = Project.open(self.directory, use_cache=True)
        cache = self.cache()
        data = cache.path.read_bytes()
        cache.path.write_bytes(data[:-1] + bytes((data[-1] ^ 1,)))
        with patch("gba_tool.startup_cache.pickle.load", side_effect=AssertionError("untrusted pickle")) as load:
            self.assertIsNone(cache.load())
            load.assert_not_called()
        reopened = Project.open(self.directory, use_cache=True)
        self.assertEqual(reopened.rom.data, original.rom.data)
