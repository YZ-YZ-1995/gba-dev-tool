"""Recover torque templates only from exact source, row and animation bytes."""
from pathlib import Path
import hashlib
import unittest

from gba_tool.move_addition import ANIMATIONS, DESCRIPTIONS, STATS, MoveAddition
from gba_tool.native_catalog import effect_templates
from gba_tool.native_torque import MAPPINGS
from gba_tool.rom import RomError


class FixtureRom:
    def __init__(self, source, image):
        self.source, self.image = source, image
        self.sha256 = hashlib.sha256(source).hexdigest()

    def read(self, offset, size):
        return bytes(self.image[offset:offset + size])


class FixtureManager:
    def __init__(self, source, image, templates):
        self.rom = FixtureRom(source, image)
        self.layout = {'count': 988, 'stats': STATS}
        self.templates = templates

    def offset(self, key):
        return {'descriptions': DESCRIPTIONS}[key]


class TorqueTemplatesTest(unittest.TestCase):
    def test_five_exact_rows_and_tampered_rows(self):
        source = Path('workspace/default/base.gba').read_bytes()
        templates = effect_templates(source)
        for move, (key, (template, row, fields, _, _)) in enumerate(MAPPINGS.items(), 983):
            with self.subTest(key=key):
                data = bytearray(source)
                expected = bytearray(row)
                for field, offset in (('power', 1), ('type', 2), ('accuracy', 3), ('pp', 4),
                                      ('chance', 5), ('target', 6), ('priority', 7), ('flags', 8), ('category', 10)):
                    expected[offset] = fields[field]
                data[STATS + move * 12:STATS + (move + 1) * 12] = expected
                data[ANIMATIONS + move * 4:ANIMATIONS + (move + 1) * 4] = source[ANIMATIONS + template * 4:ANIMATIONS + (template + 1) * 4]
                manager = FixtureManager(source, data, templates)
                self.assertEqual(MoveAddition.template_for(manager, move), template)
                data[STATS + move * 12 + 5] ^= 1
                with self.assertRaises(RomError):
                    MoveAddition.template_for(manager, move)


if __name__ == '__main__':
    unittest.main()
