"""Verify that native item bytes are explained in their specific context."""

import unittest

from gba_tool.adapters import UltimateEmerald55Adapter
from gba_tool.native_item_help import HOLD_EFFECT_DETAILS, hold_parameter_templates, item_use_details
from gba_tool.rom import RomImage
from gba_tool.rom_profiles import verified_rom_path


class NativeItemHelpTests(unittest.TestCase):
    def test_same_use_code_means_different_things_in_different_pockets(self):
        self.assertIn("队伍使用", item_use_details(1, 1))
        self.assertIn("高级球", item_use_details(2, 1))
        self.assertIn("学习招式", item_use_details(3, 1))
        self.assertIn("能量方块盒", item_use_details(5, 3))
        self.assertEqual(item_use_details(1, 3), "")

    def test_parameter_help_uses_the_verified_role(self):
        parameter = hold_parameter_templates({"id": 187})
        self.assertIn("10%", parameter[30].replace("{value}", "10"))
        self.assertIn("除数为 2", parameter[10].replace("{value}", "2"))
        self.assertIn("1/4", parameter[118].replace("{value}", "30"))
        self.assertIn("1/8", parameter[62].replace("{value}", "8"))
        self.assertIn("威力乘以约 1.2", parameter[58].replace("{value}", "10"))
        self.assertIn("100 步", hold_parameter_templates({"id": 86})[0])
        self.assertTrue(all(template.count("{value}") == 1 for template in parameter.values()))

    def test_known_labels_cover_verified_stock_item_rows(self):
        path = verified_rom_path()
        if path is None:
            self.skipTest("Verified UE55 ROM is unavailable")
        adapter = UltimateEmerald55Adapter(RomImage.from_file(path))
        self.assertLessEqual({row["hold_effect"] for row in adapter.record_index("items")}, HOLD_EFFECT_DETAILS.keys())
        potion = adapter.get_record("items", 13)
        self.assertEqual((potion["hold_effect"], potion["hold_param"], potion["item_type"]), (0, 20, 1))
        self.assertIn("原版用法为回复 20 点体力", hold_parameter_templates(potion)[0])


if __name__ == "__main__":
    unittest.main()
