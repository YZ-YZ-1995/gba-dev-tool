from types import SimpleNamespace
import unittest

from gba_tool.item_addition import ITEM_STRIDE
from gba_tool.item_placeholder import neutralize
from gba_tool.rom import RomError, RomImage


class PlaceholderTests(unittest.TestCase):
    def fixture(self):
        rom = RomImage(bytes(900 * ITEM_STRIDE))
        rom.authorize(0, len(rom.data), "test item records")
        entries = []
        records = {}
        for ident in (800, 801):
            rom.write(ident * ITEM_STRIDE + 18, b"\x18")
            fields = {"name": f"item {ident}", "description": "效果待实现", "price": 0, "hold_param": 0}
            entries.append({"kind": "items", "action": "add", "status": "placeholder",
                            "placeholder_template": 181, "target_id": ident, "fields": fields})
            records[ident] = fields.copy()
        def get_record(table, ident):
            return {**records[ident], "hold_effect": rom.read(ident * ITEM_STRIDE + 18, 1)[0]}
        manager = SimpleNamespace(offset=0, new_id_count=2, validate=lambda: [])
        project = SimpleNamespace(rom=rom, item_addition=manager,
                                  adapter=SimpleNamespace(get_record=get_record), validate=lambda: [])
        return project, entries

    def test_targeted_update_undo_and_preflight(self):
        project, entries = self.fixture()
        before = bytes(project.rom.data)
        entries[1]["fields"]["name"] = "wrong"
        with self.assertRaises(RomError):
            neutralize(project, entries)
        self.assertEqual(bytes(project.rom.data), before)
        entries[1]["fields"]["name"] = "item 801"
        self.assertEqual(neutralize(project, entries), [800, 801])
        self.assertEqual(project.adapter.get_record("items", 800)["hold_effect"], 0)
        self.assertEqual(project.adapter.get_record("items", 801)["hold_effect"], 0)
        project.rom.undo()
        self.assertEqual(bytes(project.rom.data), before)
        project.rom.redo()
        self.assertEqual(project.adapter.get_record("items", 801)["hold_effect"], 0)

    def test_post_write_validation_failure_rolls_back(self):
        project, entries = self.fixture()
        before = bytes(project.rom.data)
        project.validate = lambda: [{"severity": "error", "message": "injected"}]
        with self.assertRaisesRegex(RomError, "injected"):
            neutralize(project, entries)
        self.assertEqual(bytes(project.rom.data), before)


if __name__ == "__main__":
    unittest.main()
