import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import tkinter as tk
import unittest
from unittest.mock import patch

from gba_tool.dev_tools import FIELDS
from gba_tool.gui import Editor
from gba_tool.gui_dev_tools import DevelopmentTools, ToolResult, run_tool
from gba_tool.rom_profiles import verified_rom_path


class DevelopmentToolTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
            self.root.withdraw()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(self.root.destroy)

    def wait_for_result(self, window):
        deadline = monotonic() + 25
        while window.busy and monotonic() < deadline:
            self.root.update()
            sleep(0.02)
        self.assertFalse(window.busy, "Development tool did not complete")

    def test_editor_toolbar_opens_grouped_panel_without_a_project(self):
        editor = Editor(self.root)
        editor.buttons["development"].invoke()
        panel = editor.development_window
        self.assertIsInstance(panel, DevelopmentTools)
        self.assertEqual(panel.title(), "开发工具")
        self.assertEqual(panel.tool, "audit-capacity")
        self.assertEqual({tool for group in panel.tree.get_children()
                          for tool in panel.tree.get_children(group)}, set(FIELDS))
        self.assertTrue(panel.blueprint_button.instate(["disabled"]))
        self.assertIs(editor.show_development_tools(), panel)

    def test_loaded_project_supplies_baseline_and_saved_workspace(self):
        editor = Editor(self.root)
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "base.gba").touch()
            editor.directory = project
            editor.project = object()
            editor.last_built_rom = project / "候选.gba"
            editor.saved_working_sha256 = "a" * 64
            panel = editor.show_development_tools()
            self.assertEqual(Path(panel.variables["baseline"].get()), (project / "base.gba").resolve())
            self.assertTrue(panel.blueprint_button.instate(["!disabled"]))
            panel.tree.selection_set("emulator-smoke")
            panel._select()
            self.assertEqual(panel.variables["rom"].get(), str(editor.last_built_rom))
            panel.tree.selection_set("import-encounters")
            panel._select()
            self.assertEqual(Path(panel.variables["project"].get()), project.resolve())
            self.assertEqual(panel.variables["working_sha256"].get(), "a" * 64)
            panel.variables["project"].set(str(project / "another-project"))
            self.assertEqual(panel.variables["working_sha256"].get(), "")

    def test_tool_stays_responsive_and_exports_report(self):
        with TemporaryDirectory() as directory:
            panel = DevelopmentTools(self.root, {"baseline": "中文基准.gba"})
            self.assertEqual(panel.variables["baseline"].get(), "中文基准.gba")
            started, finish = Event(), Event()

            def worker(tool, values):
                started.set()
                if not finish.wait(5):
                    raise TimeoutError("Test worker did not receive its completion signal")
                return ToolResult(0, "", "", '{"status":"通过"}')

            with patch("gba_tool.gui_dev_tools.run_tool", side_effect=worker) as run:
                panel.run_button.invoke()
                try:
                    self.assertTrue(started.wait(2))
                    self.assertTrue(panel.busy)
                    self.assertFalse(panel.close())
                    self.root.update()
                finally:
                    finish.set()
                self.wait_for_result(panel)
                run.assert_called_once_with("audit-capacity", {"baseline": "中文基准.gba", "report": ""})
            self.assertIn("通过", panel.output.get("1.0", "end"))
            target = Path(directory) / "结果.json"
            with patch("gba_tool.gui_dev_tools.filedialog.asksaveasfilename", return_value=str(target)):
                panel.export_button.invoke()
            self.assertEqual(json.loads(target.read_bytes()), {"status": "通过"})

    def test_real_read_only_audit_from_window(self):
        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified ROM is unavailable")
        panel = DevelopmentTools(self.root, {"baseline": str(source)})
        panel.tree.selection_set("audit-content")
        panel._select()
        panel.run_button.invoke()
        self.wait_for_result(panel)
        self.assertEqual(panel.result.returncode, 0, panel.output.get("1.0", "end")[:1000])
        report = json.loads(panel.result.report)
        self.assertGreater(report["unique_identifiable_templates"], 0)
        preview = panel.output.get("1.0", "end")
        self.assertIn("可用招式模板", preview)
        self.assertIn("劈开 [ID 163]", preview)
        self.assertIn("达到指定等级 [ID 4]", preview)
        self.assertIn(163, report["template_ids"])
        self.assertTrue(panel.export_button.instate(["!disabled"]))


class ToolReportTests(unittest.TestCase):
    def test_temporary_report_is_loaded_before_removal(self):
        paths = []

        def worker(command, **_):
            path = Path(command[command.index("--json") + 1])
            paths.append(path)
            path.write_text('{"status":"pass"}', encoding="utf-8")
            return CompletedProcess(command, 0, stdout="", stderr="")

        with TemporaryDirectory() as directory:
            rom = Path(directory) / "fixture.gba"
            rom.touch()
            with patch("gba_tool.gui_dev_tools.subprocess.run", side_effect=worker):
                result = run_tool("audit-content", {"baseline": str(rom), "report": ""})
        self.assertEqual(json.loads(result.report), {"status": "pass"})
        self.assertEqual(json.loads(result.preview), {"状态": "通过"})
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths[0].exists())
