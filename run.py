"""Run from the checkout without installing anything."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

if __name__ == "__main__":
    if sys.argv[1:2] == ["tools"]:
        from scripts.toolkit import main

        raise SystemExit(main(sys.argv[2:]))
    from gba_tool.cli import main

    raise SystemExit(main())
