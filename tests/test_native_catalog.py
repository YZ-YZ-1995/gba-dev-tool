import hashlib
from pathlib import Path
import struct
import unittest

from gba_tool.rom_profiles import verified_rom_path
from gba_tool import native_catalog as nc

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"


class NativeCatalogTests(unittest.TestCase):
    def synthetic(self):
        source = bytearray(b"\xff" * 0x2000000)
        source[nc.MOVE_STATS:nc.MOVE_STATS + nc.MOVE_COUNT * nc.MOVE_STRIDE] = bytes(nc.MOVE_COUNT * nc.MOVE_STRIDE)
        source[nc.MOVE_ANIMATIONS:nc.MOVE_ANIMATIONS + nc.MOVE_COUNT * 4] = bytes(nc.MOVE_COUNT * 4)
        # Three moves: two share an effect fingerprint and an animation pointer,
        # therefore neither is identifiable; the third is unique.
        for index, effect, animation in ((1, 7, 0x1000), (2, 7, 0x1000), (3, 9, 0x2000)):
            at = nc.MOVE_STATS + index * nc.MOVE_STRIDE
            source[at] = effect
            source[at + 1] = 40
            source[at + 4] = 20
            struct.pack_into("<I", source, nc.MOVE_ANIMATIONS + index * 4, 0x08000000 + animation)
        return bytes(source)

    def test_only_uniquely_identifiable_templates_are_exposed(self):
        result = nc.effect_templates(self.synthetic())
        self.assertEqual(sorted(result), [3])
        self.assertEqual(result[3]["effect"], 9)
        self.assertEqual(result[3]["fingerprint"], [9, 0, 0, 0, 0])

    def test_group_and_range_scans_use_actual_bytes(self):
        source = self.synthetic()
        groups = nc.effect_groups(source)
        self.assertEqual(groups[7]["count"], 2)
        self.assertEqual(groups[9]["identifiable_templates"], [3])
        evolution = nc.evolution_methods(source)
        self.assertIsInstance(evolution, dict)
        held = nc.wild_item_carriers(source)
        self.assertIn("species_with_held_items", held)

    def test_registry_refuses_unimplemented_mechanics(self):
        self.assertTrue(nc.ABILITY_EFFECTS["earth_eater"]["implemented"])
        self.assertEqual(nc.ABILITY_EFFECTS["earth_eater"]["parameters"]["absorb_type"]["maximum"], 23)
        self.assertFalse(nc.ACQUISITION_PATHS["shop_inventory"]["implemented"])
        self.assertTrue(nc.ACQUISITION_PATHS["wild_carried_item"]["implemented"])
        self.assertIn(181, nc.VERIFIED_ITEM_TEMPLATES)

    @unittest.skipUnless(verified_rom_path() is not None, "verified local ROM unavailable")
    def test_real_rom_inventory_matches_the_read_only_audit(self):
        source = verified_rom_path().read_bytes()
        report = nc.catalog_report(source)
        self.assertEqual(report["move"]["native_effect_count"], 215)
        self.assertEqual(report["move"]["identifiable_effect_templates"], 835)
        self.assertIn(1, nc.effect_templates(source))
        self.assertIn(163, nc.effect_templates(source))
        self.assertEqual(report["acquisition"]["wild_carried_item"]["species_with_held_items"], 368)
        self.assertIn(24, report["item"]["hold_effects"])
        self.assertEqual(set(k for k in report["evolution"]["native_methods"]) - set(range(35)) - set(range(250, 256)), set())


if __name__ == "__main__":
    unittest.main()
