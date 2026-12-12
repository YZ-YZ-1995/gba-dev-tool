"""Learnset browsing and draft editing with a small Tk fixture."""

import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from gba_tool.gui_learnsets import ALL_COMPATIBILITIES, AVAILABLE, UNAVAILABLE, LearnsetPanel, catalog_slot_label
from gba_tool.gui_tutor_extensions import FormLearnset


class LearnsetAdapter:
    tables = dict.fromkeys(("moves", "level_up", "egg", "tm", "tm_moves", "tutor", "tutor_moves"), {})

    def __init__(self):
        self.edited = {
            "level_up": {"moves": [{"move": 2, "level": 0}, {"move": 3, "level": 7}]},
            "egg": {"moves": [3]},
            "tm": {"compatible": [True, False, True]},
            "tutor": {"compatible": [False, True]},
        }
        self.move_index = Mock(return_value=[
            {"id": 0, "name": "无招式"},
            {"id": 2, "name": "水枪", "type": 11, "category": 1, "power": 40, "accuracy": 100, "pp": 25},
            {"id": 3, "name": "摇尾巴", "type": 0, "category": 2, "power": 0, "accuracy": 100},
        ])

    def record_index(self, table):
        return self.move_index(table) if table == "moves" else self.records(table)

    def get_record(self, table, index):
        return self.edited[table]

    def records(self, table):
        return {
            "tm_moves": [{"id": 0, "move": 2}, {"id": 1, "move": 2}, {"id": 2, "move": 0}],
            "tutor_moves": [{"id": 0, "move": 3}, {"id": 1, "move": 2}],
        }[table]


class LearnsetPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk display unavailable: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.adapter = LearnsetAdapter()
        self.applied = Mock()
        self.changed = Mock()
        self.open_move = Mock()
        self.panel = LearnsetPanel(self.root, on_change=self.changed, run=lambda action: action(),
                                   on_apply=self.applied, open_move=self.open_move)
        self.panel.set_record(self.adapter, 1)

    def tearDown(self):
        self.panel.destroy()
        self.root.update_idletasks()

    def test_search_and_checked_catalog_use_native_slots(self):
        self.adapter.move_index.assert_not_called()
        self.panel.show()
        self.assertEqual(self.panel.tree.get_children(), ("level_up:0", "level_up:1", "egg:0", "tm:0", "tutor:1"))
        self.assertEqual(self.panel.tree.item("level_up:0", "values"),
                         ("水枪", "升级", "0 级", "水", "特殊", "40", "100%", ""))
        for query in ("编号 2", "ID 2", "#2"):
            self.panel.query.set(query)
            self.assertEqual(self.panel.tree.get_children(), ("level_up:0", "tm:0", "tutor:1"))
        self.panel.source.set("学习器")
        self.panel.compatibility.set(ALL_COMPATIBILITIES)
        self.panel.change_source()
        self.assertEqual(self.panel.tree.get_children(), ("tm:0", "tm:1"))
        self.panel.tree.selection_set("tm:1")
        self.panel.selection_changed()
        self.assertIn("水枪（招式编号 2）  ·  基础使用次数 25  ·  学习器目录槽位 1", self.panel.detail.get())
        self.panel.open_selected_move()
        self.open_move.assert_called_once_with(2)
        self.panel.show()
        self.assertEqual(self.panel.query.get(), "#2")
        self.adapter.move_index.assert_called_once_with("moves")

    def test_catalog_labels_use_verified_ue55_numbering_only(self):
        self.assertEqual(catalog_slot_label("tm", 0, ue55=True), "招式学习器 01")
        self.assertEqual(catalog_slot_label("tm", 119, ue55=True), "招式学习器 120")
        self.assertEqual(catalog_slot_label("tm", 120, ue55=True), "秘传机器 01")
        self.assertEqual(catalog_slot_label("tm", 127, ue55=True), "秘传机器 08")
        self.assertEqual(catalog_slot_label("tm", 120), "学习器目录槽 120")
        self.assertEqual(catalog_slot_label("tutor", 0, ue55=True), "教学目录槽 00")

    def test_missing_move_keeps_its_original_number(self):
        self.adapter.edited["egg"]["moves"] = [999]
        self.panel.show()
        self.panel.query.set("招式编号 999")
        self.assertEqual(self.panel.tree.set("egg:0", "name"), "未收录招式（招式编号 999）")
        self.panel.tree.selection_set("egg:0")
        self.panel.open_selected_move()
        self.open_move.assert_not_called()

    def test_edits_stay_in_the_draft_until_editor_applies_them(self):
        self.panel.show()
        self.panel.stage_move("level_up", 2, 5)
        self.panel.source.set("学习器")
        self.panel.compatibility.set(ALL_COMPATIBILITIES)
        self.panel.change_source()
        self.panel.tree.selection_set("tm:1")
        self.panel.edit_selected()
        self.assertTrue(self.panel.has_changes())
        self.assertEqual(self.adapter.edited["tm"]["compatible"], [True, False, True])
        self.assertEqual(self.panel.changes(), {
            "level_up": {"moves": [{"move": 2, "level": 0}, {"move": 2, "level": 5}, {"move": 3, "level": 7}]},
            "tm": {"compatible": [True, True, True]},
        })
        self.panel.apply_button.invoke()
        self.applied.assert_called_once()
        self.panel.discard()
        self.assertFalse(self.panel.has_changes())
        self.assertEqual(self.panel.changes(), {})

    def test_reserved_species_can_be_browsed(self):
        self.panel.set_record(self.adapter, 412)
        self.panel.show()
        self.panel.tree.selection_set("level_up:0")
        self.panel.remove_selected()
        self.assertIn("level_up:0", self.panel.tree.get_children())
        self.assertFalse(self.panel.has_changes())
        self.assertTrue(self.panel.add_button.instate(("disabled",)))

    def test_egg_inheritance_limit_follows_original_slots_and_draft_edits(self):
        moves = [2] * 16 + [3]
        self.adapter.edited["egg"] = {"moves": moves}
        for source in (None, "egg"):
            with self.subTest(source=source):
                self.panel.set_record(self.adapter, 339, source=source)
                self.panel.show()
                self.assertEqual(self.panel.tree.set("egg:15", "condition"), "第 16 项")
                self.panel.query.set("#3")
                self.assertEqual(self.panel.tree.set("egg:16", "condition"), "第 17 项（超限）")
                self.assertIn("仅前 16 项蛋招式可遗传", self.panel.summary.get())
                self.assertEqual(self.panel.changes(), {})

                self.panel.query.set("")
                self.panel.tree.selection_set("egg:0")
                self.panel.remove_selected()
                self.assertEqual(self.panel.tree.set("egg:15", "name"), "摇尾巴")
                self.assertEqual(self.panel.tree.set("egg:15", "condition"), "第 16 项")
                self.assertNotIn("可遗传", self.panel.summary.get())
                self.panel.discard()
                self.assertEqual(self.panel.tree.set("egg:16", "condition"), "第 17 项（超限）")
                self.assertEqual(self.adapter.edited["egg"]["moves"], [2] * 16 + [3])

    def test_form_and_reminder_rows_are_read_only(self):
        self.adapter.id = "ultimate-emerald-55"
        self.adapter.rom = SimpleNamespace(data=b"mock ROM revision")
        form = FormLearnset("测试形态", ((3, 51),), (), {"tm": (False, True, False)}, (3,), (2,))
        with patch("gba_tool.gui_learnsets.read_extensions", return_value=({1: (2,)}, {1: (form,)})):
            self.panel.show()
        self.assertIn("reminder:0", self.panel.tree.get_children())
        self.assertEqual(self.panel.visible_rows["level_up:0"].condition, "进化时（0）")
        self.panel.tree.selection_set("reminder:0")
        self.panel.remove_selected()
        self.assertFalse(self.panel.has_changes())
        self.panel.form.set(form.name)
        self.panel.change_form()
        self.assertEqual(self.panel.visible_rows["level_up:0"].condition, "51 级")
        self.assertNotIn("egg:0", self.panel.tree.get_children())
        self.assertIn("mirror_herb:0", self.panel.tree.get_children())
        self.panel.tree.selection_set("tm:1")
        self.panel.edit_selected()
        self.assertFalse(self.panel.has_changes())

    def test_locked_compatibility_shows_text_status_and_filter(self):
        self.panel.set_record(self.adapter, 1, source="tm")
        self.panel.show()
        self.assertEqual(self.panel.sources, ("tm",))
        self.assertEqual(self.panel.tree.column("#2", "id"), "status")
        self.assertEqual(self.panel.tree.get_children(), ("tm:0", "tm:1"))
        self.assertEqual(self.panel.tree.set("tm:0", "status"), AVAILABLE)
        self.assertEqual(self.panel.tree.set("tm:1", "status"), UNAVAILABLE)
        self.panel.compatibility.set(UNAVAILABLE)
        self.panel.refresh()
        self.assertEqual(self.panel.tree.get_children(), ("tm:1",))
        event = SimpleNamespace(x=116, y=52)
        with patch.object(self.panel.tree, "identify_column", return_value="#2"), \
                patch.object(self.panel.tree, "identify_region", return_value="cell"), \
                patch.object(self.panel.tree, "identify_row", return_value="tm:1"):
            self.assertEqual(self.panel.handle_status_click(event), "break")
        self.assertEqual(self.panel.changes(), {"tm": {"compatible": [True, True, True]}})
        self.assertEqual(self.panel.tree.get_children(), ())
        self.panel.compatibility.set(AVAILABLE)
        self.panel.refresh()
        self.panel.tree.selection_set("tm:0")
        self.panel.toggle_selected()
        self.assertEqual(self.panel.tree.selection(), ("tm:1",))
        self.assertEqual(self.panel.tree.focus(), "tm:1")

    def test_locked_source_preserves_search_after_adapter_commit(self):
        self.panel.set_record(self.adapter, 1, source="tm")
        self.panel.show()
        self.panel.query.set("水")
        self.panel.tree.selection_set("tm:1")
        self.panel.edit_selected()
        self.adapter.edited.update(self.panel.changes())
        self.panel.set_record(self.adapter, 1, source="tm")
        self.panel.show()
        self.assertEqual(self.panel.query.get(), "水")
        self.assertEqual(self.panel.tree.selection(), ("tm:1",))
        self.assertEqual(self.panel.tree.set("tm:1", "status"), AVAILABLE)
        self.assertFalse(self.panel.has_changes())

    def test_locked_level_up_shows_only_levels_even_for_game_form(self):
        self.adapter.id = "ultimate-emerald-55"
        self.adapter.rom = SimpleNamespace(data=b"mock ROM revision")
        form = FormLearnset("测试形态", ((3, 51),), (), {"tm": (False, True, False)}, (3,), (2,))
        self.panel.set_record(self.adapter, 1, source="level_up")
        with patch("gba_tool.gui_learnsets.read_extensions", return_value=({1: (2,)}, {1: (form,)})):
            self.panel.show()
        self.assertEqual(self.panel.tree.get_children(), ("level_up:0", "level_up:1"))
        self.assertEqual(self.panel.tree.heading("condition", "text"), "学习时机")
        self.panel.query.set("水")
        self.panel.stage_move("level_up", 2, 5)
        self.assertEqual(self.panel.query.get(), "水")
        self.panel.query.set("")
        self.panel.form.set(form.name)
        self.panel.change_form()
        self.assertEqual(self.panel.tree.get_children(), ("level_up:0",))
        self.assertEqual(self.panel.visible_rows["level_up:0"].condition, "51 级")
        self.assertFalse(self.panel.editable)
        self.assertIn("默认形态有待应用的修改", self.panel.form_hint.get())
        self.panel.discard()
        self.assertEqual(self.panel.form_hint.get(), "形态专属数据 · 仅查看")
