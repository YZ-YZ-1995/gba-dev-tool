"""Read-only preflight, or explicit evolution import into a caller-selected copy."""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool import assembled_evolutions as workflow
from gba_tool.project import Project, atomic_write
from gba_tool.rom import RomError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--applied-report", required=True, type=Path)
    parser.add_argument("--output-plan", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-working-sha256")
    parser.add_argument("--output-project", type=Path)
    parser.add_argument("--in-place", action="store_true",
                        help="Apply to the explicitly supplied independent project copy")
    parser.add_argument("--updated-report", type=Path)
    parser.add_argument("--rom", type=Path)
    args = parser.parse_args(argv)
    source = args.project.resolve(strict=True)
    output_paths = [path for path in (args.output_plan, args.updated_report, args.rom)
                    if path is not None]
    if args.rom:
        output_paths.append(Path(str(args.rom) + ".build.json"))
    outputs = [path.resolve() for path in output_paths
               if path is not None]
    if len(set(outputs)) != len(outputs):
        parser.error("Plan, updated report and ROM outputs must use distinct paths")
    if any(path.exists() or path.is_symlink() for path in output_paths):
        parser.error("Plan/report/ROM outputs must not already exist")
    project_targets = [source]
    if args.output_project:
        project_targets.append(args.output_project.resolve())
    for target in outputs:
        if any(target == directory or directory in target.parents for directory in project_targets):
            parser.error("Report/ROM outputs must be outside the input project")
        if any(parent.exists() and not parent.is_dir() for parent in target.parents):
            parser.error("Output parent must be a directory")
    if args.applied_report.stat().st_size > 8 * 1024 * 1024:
        parser.error("Applied report exceeds8 MiB")
    report = json.loads(args.applied_report.read_text(encoding="utf-8-sig"))
    project = Project.open(source)
    if args.apply:
        if not (args.updated_report and args.expected_working_sha256) or bool(args.output_project) == args.in_place:
            parser.error("--apply requires exactly one of --output-project/--in-place, plus --updated-report and --expected-working-sha256")
        target = source if args.in_place else args.output_project.resolve()
        if not args.in_place and (target.exists() or source == target or source in target.parents or target in source.parents):
            parser.error("Output project must be a new nonoverlapping directory")
        preflight = workflow.plan(project, report)
        if preflight["working_sha256"] != args.expected_working_sha256 or not preflight["ok"]:
            raise RomError("Expected ROM hash or conflict-free read-only preflight did not pass")
        if not args.in_place:
            shutil.copytree(source, target)
        copied = project if args.in_place else Project.open(target)
        result, revised = workflow.apply(copied, report, args.expected_working_sha256)
        copied.save()
        reopened = Project.open(target)
        if workflow.gen9.verify(reopened, revised)["status"] != "pass":
            raise RomError("Saved output project failed actual-report verification")
        if args.rom:
            reopened.build(args.rom)
        atomic_write(args.updated_report, (json.dumps(revised, ensure_ascii=False, indent=2) + "\n").encode("utf8"), replace=False)
        result["output_project"] = str(target)
    else:
        result = workflow.plan(project, report)
    atomic_write(args.output_plan, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf8"), replace=False)
    print(json.dumps({"applied": result["applied"], "counts": result["counts"],
                      "working_sha256": result["working_sha256"], "plan": str(args.output_plan)}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (RomError, ValueError, OSError) as error:
        raise SystemExit(str(error))
