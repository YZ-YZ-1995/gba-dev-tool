import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_next108_extra_graphics import _legacy_species_animations, extra_graphic_spans
from gba_tool.web_rom_map import load_rom_map


class ExtraGraphicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        standard = load_rom_map().report["rom"]
        path = ROOT / standard["file"]
        if not path.is_file():
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()
        if hashlib.sha256(cls.rom).hexdigest() != standard["sha256"]:
            raise ValueError("next108 标准版指纹不一致")

    def test_extended_and_relocated_frames_follow_indexes(self):
        rows = {row["start"]: row for row in extra_graphic_spans(self.rom)}
        for start, length, evidence in (
            (0x39CF48, 36, "0x01293FF4"),
            (0x1F3B098, 256, "扩展图形 186"),
            (0x1F68A98, 256, "0x00A0EE70"),
            (0x1F29598, 2048, "0x00507F5C"),
            (0x4E9F18, 128, "0x0050BE50"),
            (0x4F5318, 256, "0x0050C798"),
            (0x50E87C, 288, "0x0051021C"),
            (0x51015C, 32, "0x005102B4"),
        ):
            with self.subTest(address=hex(start)):
                self.assertEqual(rows[start]["end"], start + length)
                self.assertIn(evidence, rows[start]["note"])
        for start in (0x39CF00, 0x39CF24, 0x39F0C0, 0x129BA90, 0x13FD1EC, 0x1517000):
            self.assertNotIn(start, rows)

    def test_partial_legacy_directory_excludes_damaged_word_and_reused_space(self):
        rows = [r for r in extra_graphic_spans(self.rom) if r["label"].startswith("旧物种动画")]
        self.assertEqual([(r["start"], r["end"]) for r in rows],
                         [(0x305F68, 0x308CBC), (0x308CBC, 0x309AAC), (0x309AAC, 0x30A118)])
        self.assertEqual(self.rom[0x30A118:0x30A11C], bytes.fromhex("c49930ff"))
        self.assertIn("411", rows[-1]["note"])
        self.assertIn("未确认", rows[-1]["note"])

    def test_legacy_animation_chain_rejects_bad_commands_indices_and_aliases(self):
        damaged = bytearray(self.rom)
        for offset in (0x305F68, 0x305F74, 0x308CC0, 0x3098C8,
                       0x309AAC + 253 * 4, 0x30A114):
            with self.subTest(offset=hex(offset)):
                damaged[offset] ^= 0x40
                with self.assertRaises(ValueError):
                    list(_legacy_species_animations(damaged))
                damaged[offset] ^= 0x40
        damaged[0x308768] = 1  # Valid frame number, but the first form must use frame zero.
        with self.assertRaisesRegex(ValueError, "多形态"):
            list(_legacy_species_animations(damaged))

    def test_corrupt_dispatch_animation_or_tree_pointer_is_rejected(self):
        for address in (0x14A2BD4, 0x39CF48 + 16, 0x508B74, 0x50C85C, 0x50BE50, 0x510220):
            with self.subTest(address=hex(address)):
                changed = bytearray(self.rom)
                changed[address] ^= 1
                with self.assertRaises(ValueError):
                    list(extra_graphic_spans(changed))
