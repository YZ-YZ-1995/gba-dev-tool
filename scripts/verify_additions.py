"""End-to-end verification of all four additions on a disposable project.

Never touches the source ROM or the user's default workspace. The approved tail
arena is a TEST-ONLY fixture for allocation/journal replay; its FF bytes are not
evidence that the range is safe in an emulator or on hardware.
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool import content_config  # noqa: E402
from gba_tool.project import Project, _json_bytes, atomic_write  # noqa: E402
from gba_tool.rom import RomError  # noqa: E402
from gba_tool.rom_profiles import VERIFIED_SHA256, verified_rom_path  # noqa: E402

ARENA = (0x1F80000, 0x2000000)
ARENA_EVIDENCE = ("TEST-ONLY arena fixture for allocation and journal replay; "
                  "FF bytes do not prove gameplay safety; never use this as production evidence")

BLUEPRINT_PATH = ROOT / "docs" / "content-blueprint.example.json"
DEFAULT_REPORT = ROOT / "artifacts" / "addition-verification.json"


def verify(source):
    source = Path(source)
    initial = hashlib.sha256(source.read_bytes()).hexdigest()
    if initial != VERIFIED_SHA256:
        raise RomError(f"ROM SHA-256 differs from the verified base: {initial}")
    blueprint = content_config.load_blueprint(path=BLUEPRINT_PATH)
    report = {"source_sha256": initial, "blueprint": blueprint, "checks": []}
    with tempfile.TemporaryDirectory(prefix="gba-additions-") as temporary:
        directory = Path(temporary)
        project = Project.create(source, directory / "disposable-project")
        assert project.rom.source[ARENA[0]:ARENA[1]] == b"\xff" * (ARENA[1] - ARENA[0])
        project.approve_free(*ARENA, ARENA_EVIDENCE)

        preflight = content_config.plan(project, blueprint)
        assert preflight["status"] == "ready", preflight["errors"]
        report["plan"] = {k: preflight[k] for k in ("status", "sections", "estimated_allocation_bytes", "warnings")}
        report["checks"].append("content-plan accepts the full four-section blueprint with no errors")

        applied = content_config.apply(project, blueprint)
        assert applied["validation_errors"] == 0
        assert project.adapter.get_record("species", 1200)["stats"] == [40, 61, 54, 65, 45, 45]
        assert project.adapter.get_record("moves", 938)["power"] == 70
        assert project.adapter.get_record("abilities", 342)["name"] == "土食"
        assert project.adapter.get_record("items", 800)["name"] == "训练装置"
        assert project.adapter.get_record("species", 1)["name"] != "测试新种"
        report["checks"].append("one transaction creates all four IDs plus species learnsets, evolution and compatibility")
        report["checks"].append("original species 1 is unchanged while 1200 owns independent rows")

        checked = content_config.verify(project, blueprint)
        assert checked["status"] == "pass", [c for c in checked["checks"] if c["status"] == "fail"]
        report["verification"] = checked
        report["checks"].append(f"content-verify: {checked['summary']['passed']} checks pass, "
                                f"{checked['summary']['skipped']} skipped, 0 failed")

        expected = bytes(project.rom.data)
        project.save()
        project = Project.open(project.directory)
        assert bytes(project.rom.data) == expected
        assert content_config.verify(project, blueprint)["status"] == "pass"
        report["checks"].append("save/reopen replays the journal and verification still passes")

        assert project.rom.undo() == applied["transaction"]
        assert bytes(project.rom.data) == project.rom.source
        assert project.rom.redo() == applied["transaction"]
        assert bytes(project.rom.data) == expected
        report["checks"].append("undo restores the exact source bytes; redo restores all additions")

        output = project.build(directory / "test-only-built.gba")
        assert output.read_bytes() == expected
        report["output_sha256"] = hashlib.sha256(expected).hexdigest()
        report["checks"].append("independent ROM build matches the verified working image byte for byte")

        # Unsupported paths must be refused rather than silently written.
        rejected = dict(blueprint)
        rejected["item"] = {**blueprint["item"], "acquisition": {"shop_inventory": [{"shop": 1, "item": 800}]}}
        blocked = content_config.plan(project, rejected)
        assert blocked["status"] == "blocked"
        try:
            content_config.apply(project, rejected)
        except ValueError:
            pass
        else:
            raise AssertionError("unverified acquisition path was accepted")
        assert bytes(project.rom.data) == expected
        report["checks"].append("unverified shop acquisition is refused with no ROM byte changed")

        bad = dict(blueprint)
        bad["move"] = {**blueprint["move"], "template": 99999}
        assert content_config.plan(project, bad)["status"] == "blocked"
        report["checks"].append("a fabricated move effect template is rejected by the ROM-derived catalog")

    assert hashlib.sha256(source.read_bytes()).hexdigest() == initial
    report["source_unchanged"] = True
    report["emulator_verified"] = False
    report["arena_is_test_only"] = True
    return report


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Verify the example content blueprint in a disposable project.")
    parser.add_argument("--rom", type=Path, help="original verified ROM (defaults to local discovery)")
    parser.add_argument("--output", type=Path, help="new JSON report path (defaults to artifacts/addition-verification.json)")
    args = parser.parse_args(argv)
    source = args.rom or verified_rom_path()
    if source is None:
        parser.error("Verified local Ultimate Emerald 5.5 ROM not found. Pass --rom.")
    if args.output is not None and (args.output.suffix.lower() != ".json" or args.output.exists() or args.output.is_symlink()):
        parser.error("--output requires a new .json path")
    try:
        report = verify(source)
        output = atomic_write(args.output or DEFAULT_REPORT, _json_bytes(report), replace=args.output is None)
    except (OSError, RomError) as error:
        parser.error(str(error))
    print(json.dumps({"status": report["verification"]["status"],
                      "summary": report["verification"]["summary"],
                      "checks": report["checks"],
                      "source_unchanged": report["source_unchanged"],
                      "emulator_verified": report["emulator_verified"],
                      "report": str(output)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
