from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from gba_tool import gui_blueprint


class BlueprintDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except tk.TclError as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}") from error

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "技能蓝图.json"
        self.path.write_text('{"move":{"name":"测试招式","template":1}}', encoding="utf8")
        self.project = Mock()
        self.editor = SimpleNamespace(
            root=self.root, project=self.project, directory=self.path.parent,
            _finish_form=Mock(return_value=True), _stamp=Mock(return_value=()),
            refresh_data=Mock(), status=Mock(),
        )

    def open_dialog(self):
        dialog = gui_blueprint.show_blueprint(self.editor)
        self.addCleanup(lambda: dialog.destroy() if dialog.winfo_exists() else None)
        with patch.object(gui_blueprint.filedialog, "askopenfilename", return_value=str(self.path)):
            dialog.browse.invoke()
        return dialog

    def run_action(self, dialog, action):
        dialog.buttons[action].invoke()
        deadline = monotonic() + 3
        while dialog.running and monotonic() < deadline:
            self.root.update()
            sleep(0.01)
        self.assertFalse(dialog.running)

    def test_plan_apply_and_readback_use_current_project_without_saving(self):
        dialog = self.open_dialog()
        self.assertTrue(dialog.buttons["apply"].instate(["disabled"]))
        with (
            patch.object(gui_blueprint.content_config, "plan", return_value={"status": "ready"}) as plan,
            patch.object(gui_blueprint.content_config, "apply", return_value={"applied": ["move"]}) as apply,
            patch.object(gui_blueprint.content_config, "verify", return_value={"status": "pass"}) as verify,
        ):
            self.run_action(dialog, "plan")
            apply.assert_not_called()
            self.assertTrue(dialog.buttons["apply"].instate(["!disabled"]))
            self.run_action(dialog, "apply")
            self.assertIn("已应用", dialog.status.get())
            self.run_action(dialog, "verify")
            self.assertIn("回读验证通过", dialog.status.get())
        for operation in (plan, apply, verify):
            operation.assert_called_once_with(self.project, {"move": {"name": "测试招式", "template": 1}})
        self.editor._finish_form.assert_called_once()
        self.editor.refresh_data.assert_called_once()
        self.project.save.assert_not_called()

    def test_blocked_and_changed_blueprints_never_apply(self):
        dialog = self.open_dialog()
        with patch.object(gui_blueprint.content_config, "plan", side_effect=[
            {"status": "blocked", "errors": ["测试错误"]}, {"status": "ready"},
        ]), patch.object(gui_blueprint.content_config, "apply") as apply:
            self.run_action(dialog, "plan")
            self.assertIn("测试错误", dialog.output.get("1.0", "end"))
            self.assertTrue(dialog.buttons["apply"].instate(["disabled"]))
            self.run_action(dialog, "plan")
            self.path.write_text('{"move":{"name":"已改动","template":1}}', encoding="utf8")
            self.run_action(dialog, "apply")
            self.assertIn("重新预检", dialog.output.get("1.0", "end"))
            self.assertTrue(dialog.buttons["apply"].instate(["disabled"]))
        apply.assert_not_called()
        self.editor.refresh_data.assert_not_called()
        self.project.save.assert_not_called()

    def test_preview_resolves_live_and_proposed_references(self):
        self.path.write_text(
            '{"move":{"name":"测试招式","template":33},'
            '"species":{"name":"测试宝可梦","tm_moves":{"0":938}}}',
            encoding="utf-8",
        )
        dialog = self.open_dialog()
        records = {("moves", 33): {"id": 33, "name": "撞击"},
                   ("tm_moves", 0): {"id": 0, "move": 33},
                   ("species", 2): {"id": 2, "name": "妙蛙草"}}
        self.project.adapter.get_record.side_effect = lambda table, identifier: records[table, identifier]
        report = {"status": "ready", "new_ids": {"move": 938}, "actions": {
            "move": {"template": 33, "fields": {"type": 11}},
            "species": {"related": {
                "evolutions": [{"method": 16, "parameter": 938, "target": 2}],
                "tm": {"enable": [0]}, "tm_moves": {"0": 938}, "egg_moves": [65000],
            }},
        }}
        with patch.object(gui_blueprint.content_config, "plan", return_value=report):
            self.run_action(dialog, "plan")
        shown = dialog.output.get("1.0", "end")
        for label in ("继承模板", "撞击 [ID 33]", "水 [ID 11]", "测试招式 [ID 938]", "妙蛙草 [ID 2]",
                      "学会指定招式后升级 [ID 16]", "槽位 0 · 测试招式 [ID 938]", "未识别招式 [ID 65000]"):
            self.assertIn(label, shown)
        self.assertEqual(report["actions"]["move"]["template"], 33)

        report = {"status": "fail", "checks": [{"category": "species", "name": "tm_moves[0]", "status": "fail",
                                                "actual": 33, "expected": 938, "evidence": "test"}]}
        with patch.object(gui_blueprint.content_config, "verify", return_value=report):
            self.run_action(dialog, "verify")
        shown = dialog.output.get("1.0", "end")
        self.assertIn('"期望值": "测试招式 [ID 938]"', shown)
        self.assertIn('"实际值": "撞击 [ID 33]"', shown)
