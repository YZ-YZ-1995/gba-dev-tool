"""Plan encounters read-only, or apply a reviewed plan to a new project copy."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gba_tool.adapters import decode_text
from gba_tool.project import Project, atomic_write
from gba_tool.rom import GBA_BASE, RomError

WEIGHTS = (20, 20, 10, 10, 10, 10, 5, 5, 4, 4, 1, 1)
SELECTOR_SHA256 = "7391554c9e1d84f40bc9559884000c646e427f585385d81f7918befa80e74a21"


def project_file_hashes(directory):
    return {str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in directory.rglob("*") if path.is_file()}


def map_section(source, map_id):
    """Decode the original map section label; this does not prove access."""
    def pointer(at):
        if not 0 <= at <= len(source) - 4:
            raise RomError("Map pointer lies outside the source ROM")
        result = struct.unpack_from("<I", source, at)[0] - GBA_BASE
        if not 0 <= result < len(source):
            raise RomError("Map pointer target lies outside the source ROM")
        return result
    group, index = map_id
    group_table = pointer(0xA54698 + group * 4)
    header = pointer(group_table + index * 4)
    if header + 20 >= len(source):
        raise RomError("Map header lies outside the source ROM")
    section = source[header + 20]
    name = pointer(0x5A147C + section * 8 + 4)
    raw = source[name:min(name + 128, len(source))]
    if b"\xff" not in raw:
        raise RomError("Map section label is unterminated")
    return {"id": list(map_id), "section_id": section, "section_name": decode_text(raw)}


def plan(project, learning, evolution, expected_hash, art=None):
    working = hashlib.sha256(project.rom.data).hexdigest()
    if working != expected_hash:
        raise RomError("Project working hash does not match the reviewed input")
    if art is None:
        if learning.get("output_working_sha256") != working:
            raise RomError("Learning project working hash does not match the reviewed input")
    elif (art.get("source_working_sha256") != learning.get("output_working_sha256")
          or art.get("output_working_sha256") != working
          or art.get("actual_species") != learning.get("actual_species")
          or not art.get("source_project_unchanged") or not art.get("save_reopen_byte_identical")):
        raise RomError("Art report does not identify the reviewed learning-to-art project chain")
    if (learning.get("format") != "ue56-full-learning-development-1"
            or not evolution.get("applied")
            or learning.get("input_working_sha256") != evolution.get("working_sha256_after")):
        raise RomError("Learning and applied evolution reports do not identify the same project chain")
    actual = learning.get("actual_species")
    installed = learning.get("installed", {}).get("species", [])
    if (not isinstance(actual, dict) or len(actual) != 120 or actual != evolution.get("actual_species")
            or len(installed) != 120 or len(set(actual.values())) != 120
            or any(type(value) is not int or value < 1200 for value in actual.values())):
        raise RomError("The reports must agree on 120 distinct installed species")
    by_id = {}
    for row in installed:
        symbol, species = row.get("source_symbol"), row.get("actual_id")
        if actual.get(symbol) != species or species in by_id:
            raise RomError("Installed species mapping differs from the reviewed learning report")
        if project.adapter.get_record("species", species)["name"] != row.get("name"):
            raise RomError("Installed species name differs from the reviewed learning report")
        by_id[species] = row
    if set(by_id) != set(actual.values()):
        raise RomError("Installed species mapping is incomplete")
    selector = project.rom.source[0xB4AC8:0xB4B82]
    if (hashlib.sha256(selector).hexdigest() != SELECTOR_SHA256
            or project.rom.read(0xB4AC8, len(selector)) != selector
            or any(project.rom.read(site, 4) != project.rom.source[site:site + 4]
                   for site in (0xB4F9A, 0xB5818))):
        raise RomError("The reviewed original land slot selector differs")
    result = project.wild_encounters.plan(list(actual.values()), balanced=True)
    if not result["ok"] or result["already_present"] or result["needed"] != 120:
        raise RomError("Expected 120 new encounters and enough private duplicate slots")
    per_payload = defaultdict(list)
    for row in result["placements"]:
        row.update(name=by_id[row["species"]]["name"], source_symbol=by_id[row["species"]]["source_symbol"],
                   replaced_name=project.adapter.get_record("species", row["before"])["name"],
                   map_sections=[map_section(project.rom.source, pair) for pair in row["maps"]],
                   standard_selector_weight_percent=WEIGHTS[row["slot"]])
        per_payload[row["payload"]].append(row)
    changes = []
    for payload, rows in per_payload.items():
        table = project.wild_encounters._tables[payload]
        before = Counter()
        for slot, (_, _, species) in enumerate(table["slots"]):
            before[species] += WEIGHTS[slot]
        after = before.copy()
        for row in rows:
            after[row["before"]] -= WEIGHTS[row["slot"]]
        changes.append({"payload": payload, "maps": rows[0]["map_sections"],
                        "original_species_weights": [
                            {"id": species, "name": project.adapter.get_record("species", species)["name"],
                             "before_percent": before[species], "after_percent": after[species]}
                            for species in sorted(before)]})
    result.update(working_sha256=working, applied=False, source_commit=learning["source_commit"],
                  species_probability_changes=changes,
                  probability_scope="Conditional slot weights when the reviewed normal selector runs; abilities, other encounter paths and overall step-to-encounter rate can alter actual outcomes.",
                  distribution="Round-robin across separate reviewed land encounter tables.",
                  limitations=["Map section labels do not prove normal-game reachability.",
                               "This plan does not test capture, saving, or battle behavior.",
                               "The placements are mechanical placeholders, not habitat or progression balancing."])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--learning-report", required=True, type=Path)
    parser.add_argument("--evolution-report", required=True, type=Path)
    parser.add_argument("--art-report", type=Path)
    parser.add_argument("--expected-working-sha256", required=True)
    parser.add_argument("--output-plan", required=True, type=Path)
    parser.add_argument("--output-project", type=Path, help="Apply only to this new independent copy")
    parser.add_argument("--rom", type=Path, help="Export the incomplete development ROM from the new copy")
    args = parser.parse_args(argv)
    source = args.project.resolve(strict=True)
    output = args.output_plan.resolve()
    target = args.output_project.resolve() if args.output_project else None
    if args.rom and not target:
        parser.error("ROM export requires a new output project")
    if args.output_plan.exists() or args.output_plan.is_symlink():
        parser.error("Output plan already exists")
    if output == source or source in output.parents:
        parser.error("Output plan must be outside the input project")
    if target and (target.exists() or target.is_symlink() or target == source or source in target.parents
                   or target in source.parents or output == target or target in output.parents):
        parser.error("Output project must be new and separate from the input and plan")
    if args.rom:
        rom_outputs = [args.rom, Path(str(args.rom) + ".build.json")]
        paths = [path.resolve() for path in rom_outputs]
        if (any(path.exists() or path.is_symlink() for path in rom_outputs)
                or output in paths or len(set(paths)) != len(paths)
                or any(path == source or source in path.parents or path == target or target in path.parents
                       for path in paths)):
            parser.error("ROM outputs must be new and separate from projects and plan")
    inputs = [args.learning_report, args.evolution_report]
    if args.art_report:
        inputs.append(args.art_report)
    documents = [path.read_bytes() for path in inputs]
    if any(len(data) > 8 * 1024 * 1024 for data in documents):
        parser.error("Input report exceeds 8 MiB")
    reports = [json.loads(data) for data in documents]
    learning, evolution = reports[:2]
    art = reports[2] if args.art_report else None
    source_files = project_file_hashes(source)
    project = Project.open(source)
    result = plan(project, learning, evolution, args.expected_working_sha256, art)
    digests = [hashlib.sha256(data).hexdigest() for data in documents]
    result["learning_report_sha256"], result["evolution_report_sha256"] = digests[:2]
    if art:
        result["art_report_sha256"] = digests[2]
    if target:
        shutil.copytree(source, target)
        copied = Project.open(target)
        repeated = plan(copied, learning, evolution, args.expected_working_sha256, art)
        if repeated["placements"] != result["placements"]:
            raise RomError("Copied project no longer matches the reviewed encounter plan")
        expected = bytearray(copied.rom.data)
        for row in result["placements"]:
            struct.pack_into("<H", expected, row["offset"], row["species"])
        applied = copied.wild_encounters.apply(result["requested"], balanced=True)
        if (applied["written"] != 120 or
                [(row["offset"], row["species"]) for row in applied["placements"]] !=
                [(row["offset"], row["species"]) for row in result["placements"]]):
            raise RomError("Unexpected encounter write count")
        if copied.rom.data != bytes(expected):
            raise RomError("Encounter import changed bytes outside the reviewed slots")
        if any(row["severity"] == "error" for row in copied.validate()):
            raise RomError("Applied project failed validation")
        copied.save()
        reopened = Project.open(target)
        if (reopened.rom.data != copied.rom.data or reopened.wild_encounters.validate()
                or reopened.wild_encounters.plan(result["requested"])["needed"]):
            raise RomError("Reopened project failed encounter verification")
        if project_file_hashes(source) != source_files:
            raise RomError("Input project files changed during encounter import")
        result.update(applied=True, output_project=str(target),
                      output_working_sha256=hashlib.sha256(reopened.rom.data).hexdigest(),
                      save_reopen_verified=True, source_project_unchanged=True,
                      only_planned_encounter_bytes_changed=True,
                      learning_and_egg_bytes_unchanged=True)
        if args.rom:
            reopened.build(args.rom)
            result.update(development_rom=str(args.rom.resolve()),
                          development_rom_sha256=hashlib.sha256(args.rom.read_bytes()).hexdigest(),
                          development_rom_incomplete=True)
    atomic_write(output, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"applied": result["applied"], "count": len(result["placements"]),
                      "available": result["available_duplicate_slots"], "output_plan": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (RomError, ValueError, OSError) as error:
        raise SystemExit(str(error))
