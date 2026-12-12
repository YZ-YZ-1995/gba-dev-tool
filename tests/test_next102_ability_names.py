"""Exercise next102's ability placeholders against the named next101 image."""

import hashlib
import json
from pathlib import Path
from struct import unpack_from
from types import SimpleNamespace
import unittest

from gba_tool import native_next102_ability_names as cleanup
from gba_tool.adapters import decode_text, encode_text
from gba_tool.rom import GBA_BASE, RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


class AbilityNameCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = Path(__file__).resolve().parents[1] / "artifacts/ue56-next101-development"
        source = verified_rom_path()
        receipt = directory / "release-install.json"
        if source is None or not receipt.is_file():
            raise unittest.SkipTest("The verified next101 fixture is unavailable")
        metadata = json.loads(receipt.read_bytes())
        cls.source = source.read_bytes()
        cls.before = (directory / metadata["rom_filename"]).read_bytes()
        if hashlib.sha256(cls.before).hexdigest() != metadata["sha256"]:
            raise AssertionError("Next101 fixture differs from its release fingerprint")
        cls.name_start = unpack_from("<I", cls.before, 0x1C0)[0] - GBA_BASE
        cls.description_start = unpack_from("<I", cls.before, 0x1C4)[0] - GBA_BASE
        cls.species_start = unpack_from("<I", cls.before, 0x1D73A50)[0] - GBA_BASE

    def make_project(self):
        rom = RomImage(self.source)
        rom._data = bytearray(self.before)
        rom._snapshot = self.before
        rom.allocations = [(self.name_start, self.name_start + 388 * 13)]
        return SimpleNamespace(rom=rom, adapter=SimpleNamespace(ability_count=388, species_count=1320))

    def test_exact_change_is_one_transaction_and_can_be_undone(self):
        project = self.make_project()
        result = cleanup.install(project)
        self.assertEqual(result["cleared_count"], 70)
        actual = project.rom.data
        self.assertEqual(cleanup.verify(self.before, actual), result)
        self.assertEqual(len(project.rom.history), 1)
        self.assertEqual(
            {change.offset for change in project.rom.history[0].changes},
            {self.name_start + identifier * 13 for identifier in result["ids"]},
        )
        self.assertEqual(actual[self.name_start + 257 * 13:self.name_start + 258 * 13], encode_text("", 13))
        self.assertEqual(decode_text(actual[self.name_start + 332 * 13:self.name_start + 333 * 13]), "特上")
        project.rom.undo()
        self.assertEqual(project.rom.data, self.before)
        project.rom.redo()
        self.assertEqual(project.rom.data, actual)

    def test_user_renamed_slot_is_not_blankable(self):
        project = self.make_project()
        project.rom.write(self.name_start + 257 * 13, encode_text("已使用", 13))
        before = project.rom.data
        with self.assertRaisesRegex(RomError, "all 70"):
            cleanup.install(project)
        self.assertEqual(project.rom.data, before)
        self.assertEqual(len(project.rom.history), 1)

    def test_referenced_slot_is_not_blankable(self):
        project = self.make_project()
        project.rom._data[self.species_start:self.species_start + 2] = (257).to_bytes(2, "little")
        project.rom._snapshot = None
        before = project.rom.data
        with self.assertRaisesRegex(RomError, "referenced by a species"):
            cleanup.install(project)
        self.assertEqual(project.rom.data, before)
        self.assertFalse(project.rom.history)

    def test_changed_existing_description_fails_verification(self):
        project = self.make_project()
        cleanup.install(project)
        after = bytearray(project.rom.data)
        text_start = unpack_from("<I", after, self.description_start + 332 * 4)[0] - GBA_BASE
        after[text_start] ^= 1
        with self.assertRaisesRegex(RomError, "existing ability description changed"):
            cleanup.verify(self.before, after)


if __name__ == "__main__":
    unittest.main()
