import tkinter as tk
import unittest
from unittest.mock import Mock

from gba_tool.gui_stats import StatEditor


class StatEditorTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.on_change = Mock()
        self.editor = StatEditor(self.root, [10, 20, 30, 40, 50, 60], on_change=self.on_change)

    def test_display_order_serializes_to_rom_order(self):
        self.assertEqual([row[1] for row in self.editor._rows], ["体力", "攻击", "防御", "特攻", "特防", "速度"])
        special_attack = self.editor._rows[3][3]
        special_attack.delete(0, "end")
        special_attack.insert(0, "255")
        speed = self.editor._rows[5][3]
        speed.delete(0, "end")
        speed.insert(0, "0")
        self.assertTrue(self.editor.changed())
        self.assertEqual(self.editor.value(), [10, 20, 30, 0, 255, 60])
        self.assertEqual(self.editor._total.get(), "总和 375")

    def test_invalid_value_and_restore_are_non_destructive(self):
        attack = self.editor._rows[1][3]
        for invalid in ("", "-1", "256", "1.5", "最高"):
            with self.subTest(value=invalid):
                attack.delete(0, "end")
                attack.insert(0, invalid)
                self.assertTrue(attack.instate(["invalid"]))
                self.assertEqual(self.editor._total.get(), "总和 —")
                with self.assertRaisesRegex(ValueError, "攻击"):
                    self.editor.value()
        self.on_change.reset_mock()
        self.editor.restore()
        self.on_change.assert_called_once_with()
        self.assertFalse(self.editor.changed())
        self.assertFalse(attack.instate(["invalid"]))
        self.assertEqual(self.editor.value(), [10, 20, 30, 40, 50, 60])
        self.assertEqual(self.editor._total.get(), "总和 210")
