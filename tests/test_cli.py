import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.cli import main, parser

try:
    import gba_tool.gui  # noqa: F401  (imported so patch() can resolve the module)
except ImportError:  # Tkinter is missing from this interpreter.
    GUI_AVAILABLE = False
else:
    GUI_AVAILABLE = True
needs_gui = unittest.skipUnless(GUI_AVAILABLE, "Tkinter is unavailable in this interpreter")


class CliTests(unittest.TestCase):
    def test_rejects_invalid_input_without_traceback(self):
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            result = main(["inspect", "does-not-exist.gba"])
        self.assertEqual(result, 1)
        self.assertIn("错误", error.getvalue())
        self.assertNotIn("Traceback", error.getvalue())

    def test_hex_ids_and_gui_project_path(self):
        args = parser().parse_args(["get", "project", "moves", "0x21"])
        self.assertEqual(args.id, 33)
        args = parser().parse_args(["gui", "--project", "workspace/default"])
        self.assertEqual(args.project, "workspace/default")

    def test_web_launch_passes_project_rom_and_browser_options(self):
        cases = (
            (["web", "--latest"], None, None, True),
            (["web", "--project", "工程目录", "--no-browser"], "工程目录", None, False),
            (["web", "--rom", "标准版 ROM.gba"], None, "标准版 ROM.gba", True),
        )
        for args, project, rom, browser in cases:
            editor = Mock()
            with self.subTest(args=args), patch.dict(sys.modules, {"gba_tool.web_editor": editor}):
                self.assertEqual(main(args), 0)
                editor.main.assert_called_once_with(project=project, rom=rom, browser=browser)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            parser().parse_args(["web", "--project", "工程目录", "--rom", "标准版 ROM.gba"])
        self.assertEqual(error.exception.code, 2)

    @unittest.skipUnless(sys.platform == "win32", "Windows batch launcher")
    def test_batch_launches_browser_and_preserves_rom_path(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix="修改器 测试 ") as folder:
            directory = Path(folder).resolve()
            launcher = directory / "启动工具.bat"
            shutil.copyfile(root / launcher.name, launcher)
            (directory / "run.py").write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
            rom = str(directory / "标准版 ROM.gba")
            env = {**os.environ, "GBA_TOOL_PYTHON": sys.executable}
            for args, expected in (([], ["web", "--latest"]), ([rom], ["web", "--rom", rom])):
                with self.subTest(args=args):
                    result = subprocess.run(["cmd.exe", "/d", "/c", "call", str(launcher), *args], env=env,
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout), expected)

    @needs_gui
    def test_gui_latest_passes_startup_mode(self):
        for args in ([], ["gui"], ["gui", "--latest"]):
            with self.subTest(args=args), patch("gba_tool.gui.main") as launch:
                self.assertEqual(main(args), 0)
                launch.assert_called_once_with(None, latest=True, rom=None, tools=False)

    @needs_gui
    def test_gui_project_passes_selected_directory(self):
        with patch("gba_tool.gui.main") as launch:
            self.assertEqual(main(["gui", "--project", "workspace/default"]), 0)
        launch.assert_called_once_with("workspace/default", latest=False, rom=None, tools=False)

    @needs_gui
    def test_gui_rom_passes_selected_path(self):
        source = "已构建 ROM.gba"
        with patch("gba_tool.gui.main") as launch:
            self.assertEqual(main(["gui", "--rom", source]), 0)
        launch.assert_called_once_with(None, latest=False, rom=source, tools=False)

    @needs_gui
    def test_gui_tools_opens_inside_editor(self):
        with patch("gba_tool.gui.main") as launch:
            self.assertEqual(main(["gui", "--tools"]), 0)
        launch.assert_called_once_with(None, latest=True, rom=None, tools=True)

    def test_missing_tkinter_reports_a_usable_error(self):
        error = io.StringIO()
        with patch.dict(sys.modules, {"gba_tool.gui": None}), contextlib.redirect_stderr(error):
            result = main(["gui"])
        self.assertEqual(result, 1)
        self.assertIn("Tkinter", error.getvalue())
        self.assertNotIn("Traceback", error.getvalue())

    def test_failed_copy_does_not_save_project(self):
        project = Mock()
        project.copy_record.side_effect = ValueError("target slot is reserved")
        with patch("gba_tool.cli.Project.open", return_value=project), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["copy-record", "fixture", "species", "1", "0"]), 1)
        project.save.assert_not_called()

    def test_content_reports_return_failure_status_to_automation(self):
        cases = (("content-plan", "ready", [], 0), ("content-plan", "blocked", [], 2),
                 ("content-verify", "pass", [], 0), ("content-verify", "fail", [], 2),
                 ("content-verify", "fail", ["--output", "report.json"], 2))
        for command, status, options, expected in cases:
            with (
                self.subTest(command=command, status=status, options=options),
                patch("gba_tool.cli.execute", return_value={"status": status}),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(main([command, "fixture", *options]), expected)

    def test_cry_export_reverse_and_resource_copy_arguments(self):
        project = Mock()
        project.cries.export_wav.return_value = {"path": "cry.wav"}
        project.resources.copy_resource.return_value = {"changed": True}
        with patch("gba_tool.cli.Project.open", return_value=project), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["cry-export", "fixture", "25", "cry.wav", "--reverse"]), 0)
            self.assertEqual(main(["resource-copy", "fixture", "1", "4", "icon"]), 0)
        project.cries.export_wav.assert_called_once_with(25, "cry.wav", True)
        project.resources.copy_resource.assert_called_once_with(1, 4, "icon")
        project.save.assert_called_once_with()

    def test_real_inspect_outputs_utf8(self):
        root = Path(__file__).resolve().parents[1]
        source = verified_rom_path()
        if source is None:
            self.skipTest("No local ROM")
        result = subprocess.run([sys.executable, "-B", str(root / "run.py"), "inspect", str(source)],
                                capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("究极绿宝石 5.5", result.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
