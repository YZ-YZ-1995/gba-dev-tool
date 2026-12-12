from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import toolkit


class ToolkitTests(unittest.TestCase):
    def test_index_is_grouped_and_does_not_launch_a_script(self):
        output = StringIO()
        with redirect_stdout(output), patch.object(toolkit.subprocess, 'run') as run:
            self.assertEqual(toolkit.main([]), 0)
        for entry in ('审计', '验证', '原生工具与模拟器', '装配导入', 'import-evolutions'):
            self.assertIn(entry, output.getvalue())
        run.assert_not_called()

    def test_script_options_and_exit_code_are_preserved(self):
        options = ['--help', '--', '相对路径 带空格.json']
        script = toolkit.SCRIPTS / 'import_assembled_encounters.py'
        with patch.object(toolkit.subprocess, 'run', return_value=subprocess.CompletedProcess([], 7)) as run:
            self.assertEqual(toolkit.main(['import-encounters', *options]), 7)
        self.assertTrue(script.is_absolute())
        run.assert_called_once_with([sys.executable, '-B', '-X', 'utf8', str(script), *options], check=False)

    def test_unknown_script_is_rejected(self):
        with redirect_stderr(StringIO()), patch.object(toolkit.subprocess, 'run') as run:
            self.assertEqual(toolkit.main(['releases/build_next107.py']), 2)
        run.assert_not_called()
