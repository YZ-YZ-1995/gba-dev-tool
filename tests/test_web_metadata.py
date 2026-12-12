"""Browser labels and links preserve the adapter's native identifiers."""

from types import SimpleNamespace
import unittest

from gba_tool.web_metadata import Metadata


class MetadataTests(unittest.TestCase):
    def setUp(self):
        rows = {
            "species": {25: {"id": 25, "name": "皮卡丘", "types": [13, 13], "national_dex": 25,
                             "abilities": [9, 9, 100], "stats": [35, 55, 40, 90, 50, 50]}},
            "abilities": {9: {"id": 9, "name": "静电"}, 100: {"id": 100, "name": "避雷针"}},
            "moves": {1: {"id": 1, "name": "拍击", "type": 0, "category": 0}},
            "tm_moves": {0: {"id": 0, "move": 1}},
            "evolutions": {25: {"id": 25, "evolutions": [
                {"method": 7, "target": 26, "parameter": 93, "qualifier": 0, "auxiliary": 0},
                {"method": 0, "target": 0, "parameter": 0, "qualifier": 0, "auxiliary": 0},
            ]}},
            "items": {93: {"id": 93, "name": "雷之石"}},
            "dex": {25: {"id": 25, "category": "鼠", "description": "第一行{换行}第二行"}},
        }
        adapter = SimpleNamespace(tables=dict.fromkeys(rows), record_index=lambda table: rows[table].values(),
                                  get_record=lambda table, identifier: rows[table][identifier])
        self.metadata = Metadata(SimpleNamespace(adapter=adapter))

    def test_catalog_fields_and_links_use_names_with_native_ids(self):
        self.assertEqual([table["label"] for table in self.metadata.tables()[:4]], ["宝可梦", "特性", "招式", "道具"])
        self.assertEqual(self.metadata.rows("tm_moves"),
                         [{"id": 0, "name": "拍击", "detail": "学习器目录槽 00"}])
        species = self.metadata.detail("species", 25)
        self.assertIn("内部编号 25", species["meta"])
        fields = {field["key"]: field for field in species["fields"]}
        self.assertEqual(fields["abilities"]["choices"][0], {"id": 9, "label": "静电（编号 9）"})
        self.assertEqual(fields["abilities"]["value"], [9, 9, 100])
        self.assertEqual(species["types"], ["电"])
        self.assertEqual(fields["types"]["value"], [13, 13])
        self.assertEqual(fields["stats"]["slotLabels"][3], "速度")
        self.assertEqual(species["links"][0], {"label": "查看图鉴", "table": "dex", "id": 25})
        dex = self.metadata.detail("dex", 25)
        self.assertEqual(dex["name"], "皮卡丘")
        self.assertEqual(dex["fields"][1]["value"], "第一行\n第二行")

    def test_ev_slot_metadata_matches_rom_order_and_preserves_original_word(self):
        self.metadata.ue55 = True
        raw = 0xA6E4
        field = self.metadata._field("species", {"ev_yield": raw}, "ev_yield", "培养与孵化")
        self.assertEqual(field["value"], raw)
        self.assertEqual([(slot["label"], slot["shift"], (raw >> slot["shift"]) & 3)
                          for slot in field["evYieldSlots"]],
                         [("体力", 0, 0), ("攻击", 2, 1), ("防御", 4, 2),
                          ("特攻", 8, 2), ("特防", 10, 1), ("速度", 6, 3)])
        self.assertIn("0–3 点", field["help"])

    def test_evolution_item_catalog_and_empty_slot_keep_native_values(self):
        evolution = self.metadata.detail("evolutions", 25)
        self.assertEqual(evolution["evolution"]["parameterKinds"][7], "items")
        self.assertEqual(evolution["evolution"]["items"], [{"id": 93, "label": "雷之石（编号 93）"}])
        self.assertEqual([slot["method"] for slot in evolution["fields"][0]["value"]], [7, 0])
