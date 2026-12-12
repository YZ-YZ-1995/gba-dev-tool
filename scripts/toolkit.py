"""Discover and run the development scripts from the checkout."""

from pathlib import Path
import subprocess
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gba_tool.dev_tools import TOOLS, tool_command


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    arguments = sys.argv[1:] if argv is None else argv
    if not arguments or arguments[0] in ("-h", "--help"):
        print("用法  python run.py tools <命令> [参数]")
        print("运行 python run.py tools <命令> --help 查看参数。")
        for label, tools in TOOLS.items():
            print(f"\n{label}")
            for command, (_, summary) in tools.items():
                print(f"  {command:<19} {summary}")
        return 0

    command, *options = arguments
    for tools in TOOLS.values():
        if command in tools:
            return subprocess.run(tool_command(command, options), check=False).returncode

    print(f"未知工具 {command!r}。运行 python run.py tools 查看命令。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
