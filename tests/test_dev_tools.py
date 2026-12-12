import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.dev_tools import FIELDS, TOOL_LABELS, TOOLS, tool_arguments, tool_command


class DevToolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def file(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
        return path

    def test_shared_catalog_has_a_display_name_and_form_for_every_command(self):
        commands = {command for group in TOOLS.values() for command in group}
        self.assertEqual(commands, set(TOOL_LABELS))
        self.assertEqual(commands, set(FIELDS))
        for command in commands:
            self.assertTrue(Path(tool_command(command, ["--help"])[4]).is_file())

    def test_emulator_builds_typed_cli_arguments_for_paths_and_multiple_presses(self):
        rom = self.file("候选 有空格.gba")
        core = self.file("core.dll")
        values = {"rom": rom.name, "core": core.name, "frames": "60", "presses": "0:2:start, 33:1:a"}
        self.assertEqual(tool_arguments("emulator-smoke", values, cwd=self.root), [
            str(rom.resolve()), "--core", str(core.resolve()), "--frames", "60",
            "--press", "0:2:start", "--press", "33:1:a",
        ])
        for frames, presses in (("0", ""), ("36001", ""), ("60", "0:0:a"), ("60", "0:2:bad")):
            with self.subTest(frames=frames, presses=presses), self.assertRaises(ValueError):
                tool_arguments("emulator-smoke", {**values, "frames": frames, "presses": presses}, cwd=self.root)

    def test_evolution_applies_only_to_a_new_project_with_new_reports(self):
        self.file("source/base.gba")
        self.file("source/project.json")
        self.file("input.json")
        values = {"project": "source", "applied_report": "input.json", "report": "plan.json"}
        self.assertNotIn("--apply", tool_arguments("import-evolutions", values, cwd=self.root))
        with self.assertRaisesRegex(ValueError, "新应用报告"):
            tool_arguments("import-evolutions", {**values, "output_project": "copy"}, cwd=self.root)
        copying = {**values, "output_project": "copy", "updated_report": "result.json", "working_sha256": "a" * 64}
        result = tool_arguments("import-evolutions", copying, cwd=self.root)
        self.assertIn("--apply", result)
        self.assertNotIn("--in-place", result)
        for change in ({"output_project": "source/subdir"}, {"updated_report": "input.json"},
                       {"updated_report": "plan.json"}, {"updated_report": "copy/result.json"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                tool_arguments("import-evolutions", {**copying, **change}, cwd=self.root)
