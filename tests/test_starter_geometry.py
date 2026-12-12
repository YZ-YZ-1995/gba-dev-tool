"""Source coordinates are admitted only with their exact pinned sprite."""

import hashlib
import json
import unittest

from gba_tool import gen9_assets, starter_geometry
from gba_tool.resources import lz77_compress
from gba_tool.rom_profiles import VERIFIED_SHA256


class FakeRom:
    sha256 = VERIFIED_SHA256

    def __init__(self, decoded):
        self.data = lz77_compress(decoded)

    def pointer(self, _):
        return 0

    def read(self, at, count):
        return self.data[at:at + count]


class StarterGeometryTests(unittest.TestCase):
    def test_coordinates_and_sprite_hashes_match_pinned_source(self):
        manifest = json.loads(gen9_assets.MANIFEST_PATH.read_text(encoding="utf-8"))
        rows = {row["source_symbol"]: row for row in manifest["species"]}
        for species, symbol in ((1200, "SPECIES_SPRIGATITO"), (1203, "SPECIES_FUECOCO"),
                                (1209, "SPECIES_LECHONK"),
                                (1254, "SPECIES_WIGLETT"), (1222, "SPECIES_SMOLIV"),
                                (1258, "SPECIES_PALAFIN_ZERO")):
            source = gen9_assets.load_assets(symbol)["assets"]
            for kind, (value, digest) in starter_geometry.ROWS[species].items():
                label = kind.split("_")[0]
                with self.subTest(species=species, kind=kind):
                    self.assertEqual(rows[symbol][label + "_coords"], "MON_COORDS_SIZE(64, 64)")
                    self.assertEqual(value, bytes((0x88, int(rows[symbol][label + "_y_offset"]), 0, 0)))
                    sprite = source[label + "_sprite"]
                    self.assertEqual(hashlib.sha256(sprite).hexdigest(), digest)
                    self.assertTrue(starter_geometry.matches(FakeRom(sprite), {label: 0}, kind, species, value))
                    self.assertFalse(starter_geometry.matches(FakeRom(sprite + b"x"), {label: 0}, kind, species, value))
                    self.assertFalse(starter_geometry.matches(FakeRom(sprite), {label: 0}, kind, species, b"\x88\x00\x00\x00"))


if __name__ == "__main__":
    unittest.main()
