"""Bind audited evolution expressions to an actual completed Gen 9 import."""

import copy
import hashlib
import json
import struct

from . import gen9, gen9_evolutions as native
from .rom import RomError


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf8")).hexdigest()


def _bindings(project, report, require_complete):
    pack = gen9.load_pack()
    if (not isinstance(report, dict) or report.get("format") != "gba-gen9-plan-1"
            or report.get("applied") is not True
            or report.get("source", {}).get("commit") != native.COMMIT
            or not isinstance(report.get("entries"), list)):
        raise RomError("Evolution binding requires an actual applied Gen 9 report at the pinned commit")
    # Evolution rows are intentionally checked separately: this also permits an
    # idempotent rerun after an earlier verified evolution extension.
    checked = copy.deepcopy(report)
    for entry in checked["entries"]:
        if entry.get("kind") == "species":
            entry.pop("evolution", None)
    verified = gen9.verify(project, checked)
    if verified["status"] != "pass":
        errors = [x["check"] for x in verified["checks"] if x["status"] == "fail"]
        raise RomError("Applied report does not match current ROM fields: " + "; ".join(errors[:3]))
    species_source = {row["key"]: row for row in pack["species"]}
    move_source = {row["key"]: row for row in pack["moves"]}
    actual_species, actual_moves, entries = {}, {}, {}
    seen = set()
    for entry in report["entries"]:
        kind, key = entry.get("kind"), entry.get("key")
        if kind not in ("species", "moves") or entry.get("action") not in ("add", "exists"):
            continue
        if (kind, key) in seen:
            raise RomError("Duplicate actual-report identity: " + str((kind, key)))
        seen.add((kind, key))
        source = (species_source if kind == "species" else move_source).get(key)
        target = entry.get("target_id")
        if source is None or type(target) is not int:
            raise RomError("Unknown actual-report source identity or noninteger target")
        if kind == "species":
            if target < 1200 or target in actual_species.values():
                raise RomError("Evolution import requires distinct actually allocated new species IDs")
            # The source identity is bound by the report AND its actual stats,
            # rather than by allocation order or an upstream enum number.
            current = project.adapter.get_record("species", target)
            if any(current[field] != value for field, value in source["fields"].items()):
                raise RomError("Current species fields differ from pinned source: " + key)
            actual_species[source["source_symbol"]] = target
            entries[source["source_symbol"]] = entry
        elif key == "dragon_cheer":
            actual_moves[source["source_symbol"]] = target
    if require_complete and set(entries) != {row["source_symbol"] for row in pack["species"]}:
        raise RomError("This workflow requires all120 actually imported species in the applied report")
    audit = native.audit_evolutions()
    evidence = native._references()[3]
    # These three old IDs come from the fingerprinted native audit, and the
    # native importer rechecks their current names, callbacks and effect data.
    items = {}
    for symbol, identity in audit["item_identities"].items():
        if symbol not in ("ITEM_FIRE_STONE", "ITEM_THUNDER_STONE", "ITEM_ICE_STONE"):
            continue
        candidates = [row["item_id"] for row in evidence["existing_stones"]
                      if row["name"] == identity["name_zh"]]
        if len(candidates) != 1:
            raise RomError("Native audited stone identity is ambiguous: " + symbol)
        items[symbol] = candidates[0]
    return actual_species, actual_moves, items, entries, audit


def plan(project, applied_report, *, require_complete=True):
    """Only read the project; list ready, unchanged and refused full expressions."""
    species, moves, items, entries, audit = _bindings(project, applied_report, require_complete)
    symbols = [row["source_symbol"] for row in audit["expressions"]
               if row["source_symbol"] in entries]
    prepared = (native.plan_evolutions(project, symbols, species, items, moves)
                if symbols else {"ready": [], "refused": []})
    ready, deferred, conflicts = [], [], []
    for row in prepared["ready"]:
        previous = [value for value in project.adapter.get_record("evolutions", row["target_id"])["evolutions"]
                    if value["method"] or value["target"]]
        expected = row["fields"]["evolutions"]
        baseline = entries[row["source_symbol"]].get("evolution", {}).get("rows", [])
        entry = {**row, "previous_rows": previous,
                 "action": "already_current" if previous == expected else "write"}
        if previous not in (baseline, expected):
            conflicts.append({"source_symbol": row["source_symbol"], "target_id": row["target_id"],
                              "reason": "Current evolution differs from both the applied report and the audited result",
                              "current_rows": previous})
        else:
            ready.append(entry)
    for row in prepared["refused"]:
        symbol = row["source_symbol"]
        current = [value for value in project.adapter.get_record("evolutions", species[symbol])["evolutions"]
                   if value["method"] or value["target"]]
        if symbol == "SPECIES_GREAVARD" and current:
            from .greavard_night import ORIGINAL, DISPATCH, validate
            expected = [{"method": 19, "qualifier": 0, "parameter": 30,
                         "target": species.get("SPECIES_HOUNDSTONE"), "auxiliary": 0}]
            if (current == expected and struct.unpack("<I", project.rom.read(DISPATCH, 4))[0] != ORIGINAL
                    and not validate(project)):
                ready.append({"source_symbol": symbol, "target_id": species[symbol],
                              "fields": {"evolutions": current}, "source": row["source"],
                              "previous_rows": current, "action": "already_current"})
                continue
        if symbol in ('SPECIES_CHARCADET', 'SPECIES_POLTCHAGEIST_COUNTERFEIT') and current:
            from .evolution_items import _installed, validate
            if _installed(project.rom) and not validate(project):
                ready.append({"source_symbol": symbol, "target_id": species[symbol],
                              "fields": {"evolutions": current}, "source": row["source"],
                              "previous_rows": current, "action": "already_current"})
                continue
        deferred.append({**row, "target_id": species[symbol], "current_rows": current})
        if current:
            conflicts.append({"source_symbol": symbol, "target_id": species[symbol],
                              "reason": "An unsupported expression already has nonempty evolution rows; inspect separately",
                              "current_rows": current})
    # The imported terminal species are also covered by a complete preflight.
    # Removing evolution checks from the generic report verification must not
    # hide an unexpected outgoing edge on a species outside the40 expressions.
    for symbol in sorted(set(entries) - set(symbols)):
        current = [value for value in project.adapter.get_record("evolutions", species[symbol])["evolutions"]
                   if value["method"] or value["target"]]
        baseline = entries[symbol].get("evolution", {}).get("rows", [])
        if current != baseline:
            conflicts.append({"source_symbol": symbol, "target_id": species[symbol],
                              "reason": "Species without a pinned outgoing expression differs from the applied report",
                              "current_rows": current})
    return {"format": "ue56-assembled-evolution-plan-1", "applied": False,
            "source_commit": native.COMMIT, "assembly_report_digest": _digest(applied_report),
            "working_sha256": hashlib.sha256(project.rom.data).hexdigest(),
            "complete120_required": require_complete, "actual_species": species,
            "actual_moves": moves, "audited_existing_items": items,
            "ready": ready, "deferred": deferred, "conflicts": conflicts,
            "ok": not conflicts,
            "counts": {"ready": len(ready), "write": sum(x["action"] == "write" for x in ready),
                       "already_current": sum(x["action"] == "already_current" for x in ready),
                       "deferred": len(deferred), "conflicts": len(conflicts)},
            "policy": "Only entire proven expressions; no gender, time, multiplayer, step, coin or item-use approximation",
            "limitations": ["Only outgoing expressions of the120 new species are covered; seven older-species expressions into new species require a separate audit/import.",
                            "Greavard requires its separately installed verified 20:00 night patch; unpatched native night starts at18:00.",
                            "Lechonk needs an independently imported female form; no male-only approximation.",
                            "Dragon Cheer identity can enable Dipplin's learned-move condition; its move effect and availability remain separate.",
                            "No complete item-use menu, evolution animation or gameplay/savegame evolution regression."]}


def apply(project, applied_report, expected_working_sha256, *, require_complete=True):
    """Apply only planned complete expressions, inside one verified transaction."""
    current = hashlib.sha256(project.rom.data).hexdigest()
    if expected_working_sha256 != current:
        raise RomError("Working ROM changed since read-only evolution preflight")
    prepared = plan(project, applied_report, require_complete=require_complete)
    if not prepared["ok"]:
        raise RomError("Evolution import has existing-row conflicts; no writes performed")
    symbols = [row["source_symbol"] for row in prepared["ready"] if row["action"] == "write"]
    revised = copy.deepcopy(applied_report)
    by_symbol = {row["source_symbol"]: row for row in prepared["ready"]}
    source = {row["key"]: row["source_symbol"] for row in gen9.load_pack()["species"]}
    for entry in revised["entries"]:
        if entry.get("kind") == "species" and source.get(entry.get("key")) in by_symbol:
            row = by_symbol[source[entry["key"]]]
            entry["evolution"] = {"status": "resolved", "rows": row["fields"]["evolutions"],
                                  "reason": "Complete pinned expression through audited native condition"}
    old_at = project.adapter.species_offset("evolutions")
    old_bytes = project.rom.read(old_at, 1200 * 40)
    with project.rom.transaction("Import complete evolutions from actual assembly report"):
        if symbols:
            native.import_evolutions(project, symbols, prepared["actual_species"],
                                     prepared["audited_existing_items"], prepared["actual_moves"])
        if project.rom.read(old_at, len(old_bytes)) != old_bytes:
            raise RomError("Original species evolution rows changed")
        if gen9.verify(project, revised)["status"] != "pass":
            raise RomError("Updated actual assembly report failed byte readback")
        errors = [row for row in project.validate() if row["severity"] == "error"]
        if errors:
            raise RomError("Project validation failed after evolution import: " + errors[0]["message"])
    prepared.update(applied=True, written_expressions=len(symbols),
                    working_sha256_after=hashlib.sha256(project.rom.data).hexdigest())
    revised["evolution_extension"] = {key: prepared[key] for key in
        ("format", "source_commit", "assembly_report_digest", "working_sha256", "working_sha256_after", "written_expressions")}
    return prepared, revised
