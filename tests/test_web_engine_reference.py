"""Check the read-only reference rows and their native contexts."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from gba_tool.web_engine_reference import (
    ENGINE_TABLES, EngineReference, _EFFECT_LOOKUP, _EFFECT_LOOKUP_CODE, _EFFECT_ROOT, _EFFECT_TABLE,
)


class EngineReferenceTests(unittest.TestCase):
    def setUp(self):
        data = {
            "moves": {33: {"id": 33, "name": "撞击", "effect": 0, "flags": 0x33}},
            "items": {
                2: {"id": 2, "name": "高级球", "hold_effect": 0, "hold_param": 0, "pocket": 2, "item_type": 1},
                13: {"id": 13, "name": "伤药", "hold_effect": 0, "hold_param": 20, "pocket": 1, "item_type": 1},
                187: {"id": 187, "name": "王者之证", "hold_effect": 30, "hold_param": 10, "pocket": 1, "item_type": 4},
            },
        }
        self.reference = EngineReference(data.__getitem__)

    def test_each_engine_table_exposes_readonly_records(self):
        for table in ENGINE_TABLES:
            with self.subTest(table=table):
                info = self.reference.rows(table)[0]
                detail = self.reference.detail(table, info["id"])
                self.assertEqual(detail["table"], table)
                self.assertEqual(detail["name"], info["name"])
                self.assertTrue(detail["readonly"])
                self.assertTrue(detail["fields"])

    def test_flags_look_up_single_bits_instead_of_full_byte_values(self):
        rows = self.reference.rows("engine_move_flags")
        self.assertEqual([row["id"] for row in rows], [1, 2, 4, 8, 16, 32, 64, 128])
        field = self.reference.detail("engine_move_flags", 1)["fields"][-1]
        self.assertIn("撞击（编号 33）", field["value"])
        self.assertIn("完整字节 0x33", field["value"])

    def test_reference_uses_include_matches_beyond_representative_examples(self):
        moves = {identifier: {"id": identifier, "name": f"验证招式{identifier}", "effect": 0, "flags": 1}
                 for identifier in range(33, 43)}
        reference = EngineReference({"moves": moves}.__getitem__)
        detail = reference.detail("engine_move_effects", 0)
        self.assertEqual(len(detail["links"]), 5)
        self.assertEqual([entry["id"] for entry in detail["engineUses"]], list(moves))

    def test_parameters_show_native_examples_and_usage_codes_use_the_pocket(self):
        parameter = self.reference.detail("engine_hold_parameters", 30)
        self.assertIn("携带效果编号 30", parameter["meta"])
        self.assertIn("王者之证（编号 187） · 参数 10", parameter["fields"][-1]["value"])
        use = self.reference.detail("engine_item_types", 1)
        pockets = {field["label"]: field["value"] for field in use["fields"]}
        self.assertIn("伤药（编号 13）", pockets["道具"])
        self.assertIn("高级球（编号 2）", pockets["精灵球"])
        search = next(row["searchText"] for row in self.reference.rows("engine_item_types") if row["id"] == 1)
        self.assertIn("伤药", search)
        with self.assertRaises(KeyError):
            self.reference.detail("engine_item_types", 255)

    def test_native_evidence_requires_the_raw_byte_and_live_dispatch_signature(self):
        move = {"id": 33, "name": "撞击", "effect": 0, "flags": 0x33,
                "power": 40, "description": "使出全身的力量{换行}撞向对方。"}
        row_start = 0x100 + 12 * move["id"]
        reads = {(_EFFECT_LOOKUP, len(_EFFECT_LOOKUP_CODE)): _EFFECT_LOOKUP_CODE, (row_start, 1): b"\0"}
        rom = Mock()
        rom.read.side_effect = lambda at, size: reads[at, size]
        rom.pointer.side_effect = {_EFFECT_ROOT: _EFFECT_TABLE, _EFFECT_TABLE: 0xA545EC}.__getitem__
        adapter = SimpleNamespace(tables={"moves": {"offset": 0x100, "stride": 12}}, rom=rom,
                                  get_record=lambda _table, _identifier: move)
        reference = EngineReference(lambda table: {33: move}, adapter=adapter)
        entry = reference.detail("engine_move_effects", 0)
        self.assertEqual(entry["links"], [{"label": "撞击（编号 33）", "table": "moves", "id": 33}])
        self.assertIn("脚本入口 0x00A545EC", entry["fields"][-2]["value"])
        self.assertIn(f"字段文件偏移 0x{row_start:08X}", entry["fields"][-1]["value"])
        self.assertIn("使出全身的力量 撞向对方。", entry["fields"][-1]["value"])
        self.assertEqual(entry["engineUses"][0]["evidence"], entry["fields"][-1]["value"])
        reads[_EFFECT_LOOKUP, len(_EFFECT_LOOKUP_CODE)] = b"\0" * len(_EFFECT_LOOKUP_CODE)
        reads[row_start, 1] = b"\x01"
        fields = reference.detail("engine_move_effects", 0)["fields"]
        self.assertNotIn("dispatch", {field["key"] for field in fields})
        self.assertNotIn("字段文件偏移", fields[-1]["value"])


if __name__ == "__main__":
    unittest.main()
