import tkinter as tk
import unittest
from unittest.mock import Mock

from gba_tool import native_basculin_evolution as basculin, native_bisharp_evolution as bisharp
from gba_tool import native_walking_evolution as walking
from gba_tool.gui_evolutions import EvolutionEditor


def evolution(method=0, target=0, parameter=0, qualifier=0, auxiliary=0):
    return dict(method=method, target=target, parameter=parameter, qualifier=qualifier, auxiliary=auxiliary)


class EvolutionEditorTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.source = [evolution(), evolution(253, 79, 65535, 255, 82), *[evolution() for _ in range(8)]]
        self.on_change = Mock()
        self.editor = EvolutionEditor(self.root, self.source, species={"喷火龙": 6, "杰尼龟": 7},
                                      methods={"达到指定等级": 4, "使用进化道具": 7, "学会指定招式": 16},
                                      items={"月之石 [编号 94]": 94, "火之石 [编号 95]": 95},
                                      moves={"精神强念 [编号 94]": 94, "滚动 [编号 205]": 205},
                                      on_change=self.on_change)

    def test_used_slot_selected_and_unknown_original_preserved(self):
        self.assertEqual(self.editor._tree.selection(), ("1",))
        self.assertIn("253", self.editor._method.get())
        self.assertIn("79", self.editor._target.get())
        self.assertEqual(self.editor.value(), self.source)
        self.assertFalse(self.editor.changed())
        self.on_change.assert_not_called()

    def test_empty_slots_can_be_populated_and_cleared_without_reordering(self):
        self.editor._tree.selection_set("0")
        self.editor._select_slot()
        self.editor._method.set("达到指定等级")
        self.assertEqual(self.editor._parameter_name.get(), "等级")
        self.editor._target.set("6")
        self.editor._filter_targets()
        self.assertEqual(tuple(self.editor._target["values"]), ("喷火龙",))
        self.editor._variables["parameter"].set("0x24")
        self.assertEqual(self.editor.value(), [evolution(4, 6, 36), *self.source[1:]])
        self.assertTrue(self.editor.changed())
        self.editor._tree.selection_set("1")
        self.editor._select_slot()
        self.editor._tree.selection_set("0")
        self.editor._select_slot()
        self.assertEqual(self.editor._variables["parameter"].get(), "0x24")
        self.editor._clear_button.invoke()
        self.assertEqual(self.editor.value(), self.source)
        self.assertFalse(self.editor.changed())

    def test_invalid_pending_value_reports_slot_and_field(self):
        self.editor._variables["qualifier"].set("256")
        with self.assertRaisesRegex(ValueError, "槽位 2.*条件标记"):
            self.editor.value()

    def test_referenced_parameters_show_catalog_names_and_round_trip_numbers(self):
        self.editor._tree.selection_set("0")
        self.editor._select_slot()
        self.editor._method.set("使用进化道具")
        self.editor._target.set("喷火龙")
        self.editor._parameter_choice.set("月之")
        self.editor._filter_parameters()
        self.assertEqual(tuple(self.editor._parameter_choice["values"]), ("月之石 [编号 94]",))
        self.editor._parameter_choice.set("月之石 [编号 94]")
        self.assertEqual(self.editor._tree.set("0", "parameter"), "月之石 [编号 94]")
        self.assertEqual(self.editor.value()[0], evolution(7, 6, 94))

        self.editor._method.set("学会指定招式")
        self.assertEqual(self.editor._parameter_choice.get(), "精神强念 [编号 94]")
        self.editor._parameter_choice.set("0xCD")
        self.editor._filter_parameters()
        self.assertEqual(tuple(self.editor._parameter_choice["values"]), ("滚动 [编号 205]",))
        self.assertEqual(self.editor._tree.set("0", "parameter"), "滚动 [编号 205]")
        self.assertEqual(self.editor.value()[0], evolution(16, 6, 205))

    def test_release_specific_requirements_use_the_native_row_context(self):
        walker, target = next(iter(walking.SPECIES.items()))
        rows = [evolution(walking.METHOD, target, walking.REQUIRED_STEPS)]
        editor = EvolutionEditor(self.root, rows, species={"巴布土拨": target}, methods={"亲密度或步数条件": 1},
                                 species_id=walker, on_change=self.on_change)
        self.assertEqual(editor._tree.set("0", "parameter"), "步数 1000")
        self.assertEqual(editor.value(), rows)

        for species, rows, target, requirement in (
            (bisharp.SPECIES, [bisharp.ROW], bisharp.TARGET, "同类 3 次"),
            (basculin.SPECIES, [dict(zip(basculin.FIELDS, basculin.NEW_ROWS[0]))], basculin.MALE, "294 点"),
        ):
            with self.subTest(species=species):
                editor = EvolutionEditor(self.root, rows, species={"测试对象": target}, methods={},
                                         items={"头领凭证": bisharp.ITEM}, species_id=species, on_change=self.on_change)
                self.assertIn(requirement, editor._tree.set("0", "method"))
                self.assertEqual(editor.value(), rows)
