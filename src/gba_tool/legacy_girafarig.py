"""Bind Girafarig's SV evolution to actual imported records without changing other species."""

import csv
import hashlib
import io
import json

from . import gen9, gen9_evolutions, gen9_learnsets
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


def _evidence():
    root = gen9_learnsets.ROOT
    source = json.loads(gen9_learnsets._checked(gen9_learnsets.LEARNSETS_PATH,
                                                gen9_learnsets.LEARNSETS_SHA256))
    header_path = "src/data/pokemon/species_info/gen_2_families.h"
    header = gen9_learnsets._checked(root / "references/ue56-upstream" / header_path,
                                     source["source_sha256"][header_path]).decode("utf8")
    begin = header.index("[SPECIES_GIRAFARIG]")
    end = header.index("[SPECIES_FARIGIRAF]", begin)
    expression = (".evolutions = EVOLUTION({EVO_LEVEL, 0, SPECIES_FARIGIRAF, "
                  "CONDITIONS({IF_KNOWS_MOVE, MOVE_TWIN_BEAM})})")
    if expression not in header[begin:end]:
        raise RomError("Pinned Girafarig evolution expression differs")
    path = "tools/learnset_helpers/porymoves_files/sv.json"
    sv = json.loads(gen9_learnsets._checked(root / "references/ue56-upstream" / path,
                                           source["source_sha256"][path]))
    learned = [row for row in sv["GIRAFARIG"]["LevelMoves"] if row["Move"] == "MOVE_TWIN_BEAM"]
    if learned != [{"Level": 32, "Move": "MOVE_TWIN_BEAM"}]:
        raise RomError("Pinned Girafarig level-up source differs")
    provenance = json.loads(gen9_learnsets._checked(gen9_evolutions.PROVENANCE_PATH,
                                                     gen9_evolutions.PROVENANCE_SHA256))
    entry = next(row for row in provenance["files"] if row["path"].endswith("pokemon_evolution.csv"))
    data = gen9_learnsets._checked(root / entry["path"], entry["sha256"])
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    rows = [row for row in rows if row["evolved_species_id"] == "981" and row["version_group_id"] == "25"]
    ignored = {"id", "evolved_species_id", "version_group_id", "is_default"}
    if len(rows) != 1 or {k: v for k, v in rows[0].items() if k not in ignored and v not in ("", "0")} != {
            "evolution_trigger_id": "1", "known_move_id": "888"}:
        raise RomError("Independent SV evolution conditions differ")
    return source["commit"]


def plan(project, report):
    """Read-only preflight using report IDs and the original unmodified Girafarig rows."""
    commit = _evidence()
    if (hashlib.sha256(project.rom.source).hexdigest() != VERIFIED_SHA256
            or not isinstance(report, dict) or report.get("format") != "gba-gen9-plan-1"
            or not report.get("applied") or report.get("source", {}).get("commit") != commit):
        raise RomError("Expected fingerprinted source and applied pinned assembly report")
    gen9_evolutions._guard(project, gen9_evolutions._references()[3])
    entries = report.get("entries", [])
    pack = gen9.load_pack()
    chosen = {}
    for kind, key in (("species", "farigiraf"), ("moves", "twin_beam")):
        matches = [row for row in entries if row.get("kind") == kind and row.get("key") == key
                   and row.get("action") == "add"]
        if len(matches) != 1 or type(matches[0].get("target_id")) is not int:
            raise RomError("Missing unique actually imported identity: " + key)
        row = matches[0]
        actual = project.adapter.get_record(kind, row["target_id"])
        if any(actual.get(field) != value for field, value in row["fields"].items()):
            raise RomError("Imported record differs from applied report: " + key)
        pinned = next(item for item in pack[kind] if item["key"] == key)
        if (actual["name"].strip() != pinned["name"]
                or any(actual.get(field) != value for field, value in pinned["fields"].items())):
            raise RomError("Imported record differs from pinned source identity: " + key)
        chosen[key] = row["target_id"]
    if chosen["farigiraf"] < 1200 or chosen["twin_beam"] < 938:
        raise RomError("Unexpected original record in new identity mapping")
    if project.adapter.get_record("species", 203)["name"].strip() != "麒麟奇":
        raise RomError("Original species 203 is not Girafarig")
    levels = project.adapter.get_record("level_up", 203)["moves"]
    baseline_levels = project.adapter._baseline_record("level_up", 203)["moves"]
    evo = project.adapter.get_record("evolutions", 203)["evolutions"]
    baseline_evo = project.adapter._baseline_record("evolutions", 203)["evolutions"]
    if levels != baseline_levels or evo != baseline_evo or any(row["method"] or row["target"] for row in evo):
        raise RomError("Original Girafarig learnset or evolution slots changed")
    if any(row["move"] == chosen["twin_beam"] for row in levels):
        raise RomError("Original Girafarig already contains mapped move")
    new_levels = levels.copy()
    at = next((i for i, row in enumerate(new_levels) if row["level"] > 32), len(new_levels))
    new_levels.insert(at, {"move": chosen["twin_beam"], "level": 32})
    evolution = {"method": 16, "qualifier": 0, "parameter": chosen["twin_beam"],
                 "target": chosen["farigiraf"], "auxiliary": 0}
    return {"format": "ue56-legacy-girafarig-plan-1", "working_sha256": hashlib.sha256(project.rom.data).hexdigest(),
            "source_commit": commit, "species_id": 203, **chosen, "previous_levels": levels,
            "new_levels": new_levels, "evolution": evolution,
            "limitations": ["Twin Beam battle mechanisms and animation require separate verification on the target ROM.",
                            "Existing Girafarig above level 32 needs the native move reminder to learn Twin Beam."]}


def apply(project, report, expected_working_sha256):
    """Apply after other original-evolution-preserving imports; caller owns save/build."""
    result = plan(project, report)
    if expected_working_sha256 != result["working_sha256"]:
        raise RomError("Project changed since Girafarig preflight")
    adapter, rom = project.adapter, project.rom
    evolutions_at = adapter.species_offset("evolutions")
    original_evolutions = rom.read(evolutions_at, 1200 * 40)
    level_at = adapter.species_offset("level_up")
    original_level_pointers = rom.read(level_at, 1200 * 4)
    with rom.transaction("Add native Girafarig evolution"):
        adapter.update_record("level_up", 203, {"moves": result["new_levels"]})
        adapter.update_record("evolutions", 203, {"evolutions": [result["evolution"]]})
        if adapter.get_record("level_up", 203)["moves"] != result["new_levels"]:
            raise RomError("Girafarig learning readback differs")
        after_evo = adapter.get_record("evolutions", 203)["evolutions"]
        if after_evo[0] != result["evolution"] or any(row["method"] or row["target"] for row in after_evo[1:]):
            raise RomError("Girafarig evolution readback differs")
        for start, size, previous, stride in ((evolutions_at, 1200 * 40, original_evolutions, 40),
                                              (level_at, 1200 * 4, original_level_pointers, 4)):
            current = rom.read(start, size)
            lo, hi = 203 * stride, 204 * stride
            if current[:lo] != previous[:lo] or current[hi:] != previous[hi:]:
                raise RomError("An unrelated original species table row changed")
        errors = [row for row in project.validate() if row["severity"] == "error"]
        if errors:
            raise RomError("Project validation failed: " + errors[0]["message"])
    result.update(applied=True, working_sha256_after=hashlib.sha256(rom.data).hexdigest())
    return result
