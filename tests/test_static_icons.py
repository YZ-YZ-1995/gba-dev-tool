import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool import static_icons
from gba_tool.rom import RomError, RomImage


SOURCE = Path("workspace/default/base.gba")


class Resources:
    def __init__(self, rom):
        self.rom = rom
        self.cell = 0xF2A024

    def _species_count(self):
        return 1320

    def _icon_palette_reference(self, species):
        return {"index": 0}

    def _pointer_at(self, species, kind):
        return self.cell

    def _asset(self, species, kind):
        return {"decoded": b"\0" * 1024}


@unittest.skipUnless(SOURCE.exists(), "fingerprinted source ROM is unavailable")
class StaticIconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_bytes()
        if hashlib.sha256(cls.source).hexdigest() != static_icons.SOURCE_SHA256:
            raise unittest.SkipTest("source ROM fingerprint differs")

    def setUp(self):
        self.rom = RomImage(self.source)
        static_icons.authorize(self.rom)
        self.resources = Resources(self.rom)
        self.rom.authorize(self.resources.cell, self.resources.cell + 4, "isolated test icon cell")
        # Test-only bytes: their source ownership is not asserted for actual builds.
        start = self.source.find(b"\xff" * 2048, 0, 0x4D3142)
        self.assertGreaterEqual(start, 0)
        self.rom.add_free_range(start, start + 2048)
        self.project = SimpleNamespace(rom=self.rom, resources=self.resources)

    def test_install_and_undo_redo(self):
        before = self.rom.data
        result = static_icons.install(self.project, 1206, b"\x32" * 512, 0)
        self.assertEqual(result["code_bytes"], 180)
        self.assertEqual(static_icons.helper(self.rom), result["code_offset"])
        self.assertEqual(static_icons.icon_offset(self.rom, 1206, 0x0A000000 + result["icon_offset"]),
                         result["icon_offset"])
        from gba_tool.resource_manager import ResourceManager
        manager = ResourceManager.__new__(ResourceManager)
        manager.rom = self.rom
        manager._pointer_at = lambda species, kind, source=False: self.resources.cell
        decoded = manager._asset(1206, "icon")
        self.assertTrue(decoded["static_icon"])
        self.assertEqual(decoded["decoded"], b"\x32" * 512)
        self.assertEqual(decoded["frame_count"], 1)
        installed = self.rom.data
        self.rom.undo()
        self.assertEqual(self.rom.data, before)
        self.assertIsNone(static_icons.helper(self.rom))
        self.rom.redo()
        self.assertEqual(self.rom.data, installed)
        self.assertEqual(static_icons.helper(self.rom), result["code_offset"])
        with self.assertRaises(RomError):
            static_icons.icon_offset(self.rom, 1, 0x0A000000 + result["icon_offset"])

    def test_failure_rolls_back_code_allocations_and_hooks(self):
        before = self.rom.data
        original_write = self.rom.write

        def fail_last(offset, data, *args, **kwargs):
            if offset == self.resources.cell:
                raise RomError("injected failure")
            return original_write(offset, data, *args, **kwargs)

        with patch.object(self.rom, "write", side_effect=fail_last):
            with self.assertRaisesRegex(RomError, "injected failure"):
                static_icons.install(self.project, 1206, b"\x32" * 512, 0)
        self.assertEqual(self.rom.data, before)
        self.assertEqual(self.rom.allocations, [])
        self.assertIsNone(static_icons.helper(self.rom))

    def test_rejects_mismatched_palette_and_tampered_helper(self):
        with self.assertRaisesRegex(RomError, "palette"):
            static_icons.install(self.project, 1206, b"\x32" * 512, 1)
        result = static_icons.install(self.project, 1206, b"\x32" * 512, 0)
        self.rom.write(result["code_offset"], b"\0")
        with self.assertRaisesRegex(RomError, "hooks or owned helper"):
            static_icons.helper(self.rom)

    def test_second_species_reuses_existing_helper(self):
        first = static_icons.install(self.project, 1206, b"\x32" * 512, 0)
        self.resources.cell += 4
        self.rom.authorize(self.resources.cell, self.resources.cell + 4, "second test icon cell")
        second = static_icons.install(self.project, 1207, b"\x45" * 512, 0)
        self.assertEqual(first["code_offset"], second["code_offset"])
        self.assertNotEqual(first["icon_offset"], second["icon_offset"])
        self.rom.undo()
        self.assertEqual(static_icons.helper(self.rom), first["code_offset"])

    def test_duplicate_recovery_audits_only_verified_added_static_icons(self):
        from gba_tool.extra_duplicate_recovery import ExtraDuplicateRecovery

        result = static_icons.install(self.project, 1206, b"\x32" * 512, 0)
        ordinary_cell = 0xF22FA8
        self.rom.pointer(ordinary_cell)
        recovery = ExtraDuplicateRecovery.__new__(ExtraDuplicateRecovery)
        recovery.rom = self.rom
        recovery.adapter = SimpleNamespace(species_count=1207)
        recovery.resources = SimpleNamespace(_pointer_at=lambda species, kind:
            self.resources.cell if (species, kind) == (1206, "icon") else ordinary_cell)
        recovery._retired = lambda: [True, True]
        recovery.prepare = lambda: {"owners": [(0xBE22AC, 0xBE22AC + 811)]}
        self.assertEqual(recovery.validate(), [])

        recovery.prepare = lambda: {"owners": [(result["icon_offset"], result["icon_offset"] + 512)]}
        self.assertIn("retired", recovery.validate()[0]["message"])
        recovery.prepare = lambda: {"owners": [(0xBE22AC, 0xBE22AC + 811)]}
        for target in ((1, "icon"), (1206, "front_sprite")):
            recovery.resources._pointer_at = lambda species, kind: (
                self.resources.cell if (species, kind) == target else ordinary_cell)
            with self.subTest(target=target), self.assertRaises(RomError):
                recovery.validate()

        recovery.resources._pointer_at = lambda species, kind: (
            self.resources.cell if (species, kind) == (1206, "icon") else ordinary_cell)
        with patch.object(static_icons, "helper", return_value=None), self.assertRaises(RomError):
            recovery.validate()

    def test_exact_registered_palette_changes_only_the_added_species_slot(self):
        from gba_tool.resource_manager import ICON_PALETTE_IDS, ICON_PALETTE_TABLE
        cell = ICON_PALETTE_IDS + 1
        self.rom.authorize(cell, cell + 1, "test palette slot")
        self.resources._layout_offset = lambda key, fallback: cell - 1206
        palette = self.rom.read(self.rom.pointer(ICON_PALETTE_TABLE), 32)
        with self.assertRaisesRegex(RomError, "palette differs"):
            static_icons.install(self.project, 1206, b"\x32" * 512, 0, b"\0" * 32)
        previous = self.rom.read(cell, 1)
        static_icons.install(self.project, 1206, b"\x32" * 512, 0, palette)
        self.assertEqual(self.rom.read(cell, 1), b"\0")
        self.rom.undo()
        self.assertEqual(self.rom.read(cell, 1), previous)


if __name__ == "__main__":
    unittest.main()
