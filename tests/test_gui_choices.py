"""GUI labels retain the ROM's native numbers."""

import unittest

from gba_tool import gui_choices as choices
from gba_tool.adapters import SPECIES_OFFSETS
from gba_tool.native_catalog import MOVE_STATS, MOVE_STRIDE
from gba_tool.rom_profiles import verified_rom_path


class ChoiceTests(unittest.TestCase):
    def test_species_and_moves_use_the_same_native_type_numbers(self):
        species = choices.options_for("species", "types", [12, 23])
        self.assertEqual(species, choices.options_for("moves", "type", 23))
        self.assertEqual(species["一般 [ID 0]"], 0)
        self.assertEqual(species["草 [ID 12]"], 12)
        self.assertEqual(species["妖精 [ID 23]"], 23)
        self.assertNotIn(9, species.values())
        self.assertNotIn(18, species.values())

    def test_unknown_values_are_kept_only_in_the_original_record_choices(self):
        options = choices.options_for("species", "types", [9, 12])
        self.assertEqual(options[choices.identifier_label("species", "types", 9)], 9)
        self.assertNotIn(9, choices.options_for("species", "types", 12).values())
        self.assertEqual(choices.options_for("species", "gender_ratio", 50)["未识别 [ID 50]"], 50)

    def test_labels_are_scoped_to_the_binary_field(self):
        self.assertEqual(choices.identifier_label("moves", "category", 2), "变化")
        self.assertIsNone(choices.options_for("dex", "category"))
        self.assertEqual(choices.identifier_label("evolutions", "method", 7), "使用进化道具")
        self.assertEqual(choices.identifier_label("evolutions", "method", 0), "未识别 [ID 0]")

    def test_verified_placeholder_labels_do_not_translate_project_names(self):
        row = {"id": 377, "name": "Bag Arrow"}
        self.assertEqual(choices.record_name("items", row), "Bag Arrow")
        self.assertEqual(choices.record_name("items", row, ue55=True), "背包箭头（占位）")
        self.assertEqual(choices.record_name("items", {"id": 0, "name": "？？？？"}, ue55=True), "无道具")
        self.assertEqual(choices.record_name("items", {"id": 792, "name": "测试道具"}, ue55=True), "测试道具")

    def test_engine_hints_explain_verified_bits_and_keep_unknown_bits_visible(self):
        self.assertEqual(choices.field_explanation("species", "ev_yield", 0x8084),
                         "击倒获得：攻击 +1，速度 +2 · 未识别位 0x8000")
        self.assertEqual(choices.field_explanation("moves", "flags", 0xC3),
                         "接触 · 可被守住挡下 · 容易击中要害 · 未识别位 0x80")
        self.assertEqual(choices.field_explanation("moves", "effect", 255), "")

    def test_names_match_representative_verified_rom_records(self):
        path = verified_rom_path()
        if path is None:
            self.skipTest("Verified UE55 ROM is unavailable")
        data = path.read_bytes()
        for species, type_names, growth, egg_groups in (
            (1, ["草", "毒"], "中等慢", ["怪兽", "植物"]),
            (25, ["电", "电"], "中等快", ["陆上", "妖精"]),
            (35, ["妖精", "妖精"], "快", ["妖精", "妖精"]),
            (150, ["超能力", "超能力"], "慢", ["未发现", "未发现"]),
            (301, ["虫", "地面"], "不规则", ["虫", "虫"]),
            (306, ["草", "草"], "波动", ["妖精", "植物"]),
        ):
            with self.subTest(species=species):
                at = SPECIES_OFFSETS["species"] + 28 * species
                self.assertEqual([choices.identifier_label("species", "types", v) for v in data[at + 6:at + 8]], type_names)
                self.assertEqual(choices.identifier_label("species", "growth", data[at + 19]), growth)
                self.assertEqual([choices.identifier_label("species", "egg_groups", v) for v in data[at + 20:at + 22]], egg_groups)

        for move, move_type, category in (
            (33, "一般", "物理"), (45, "一般", "变化"), (52, "火", "特殊"),
        ):
            with self.subTest(move=move):
                at = MOVE_STATS + MOVE_STRIDE * move
                self.assertEqual(choices.identifier_label("moves", "type", data[at + 2]), move_type)
                self.assertEqual(choices.identifier_label("moves", "category", data[at + 10]), category)


if __name__ == "__main__":
    unittest.main()
