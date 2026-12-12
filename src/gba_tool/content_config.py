"""Unified configuration, application and verification of the four UE55 additions.

The blueprint is a plain JSON object. It never invents new engine structures:
species fields go through the existing 19-table layout, the move effect is a
uniquely identifiable native template, the ability trigger is the verified
native hook, and item acquisition uses the engine's existing wild-held-item
records. Anything outside those reviewed paths is reported as unsupported
instead of being silently written.

All writes happen inside one ROM transaction, so a single validation failure
rolls back every addition, pointer change and allocation together.
"""

import hashlib
import json
from pathlib import Path

from . import native_catalog
from .adapters import EGG_MOVE_LIMIT
from .move_addition import EDITABLE as MOVE_EDITABLE
from .rom import RomError


BLUEPRINT_FORMAT = "gba-content-blueprint-1"
NEW_IDS = {"move": 938, "item": 800, "ability": 342, "species": 1200}
ORDER = ("move", "item", "ability", "species")
SPECIES_DIRECT = {"name", "stats", "types", "catch_rate", "exp_yield", "ev_yield", "items",
                  "gender_ratio", "egg_cycles", "friendship", "growth", "egg_groups", "abilities"}
SPECIES_RELATED = {"evolutions", "level_up", "egg_moves", "tm", "tutor", "tm_moves", "tutor_moves"}
ITEM_FIELDS = {"name", "price", "hold_param", "hold_effect", "description"}
ABILITY_FIELDS = {"name", "description", "effect", "absorb_type"}
ACQUISITION_SUPPORTED = {"wild_carriers"}

LIMITATIONS = [
    "Static ROM/data validation and CPU-level native subroutines only; no full emulator or hardware battle, evolution, shop or save regression.",
    "The added species shares national dex entry 1 and the original cry/sprite/icon data; those resources are placeholders, not new artwork.",
    "The first ID per category is 1200 / 938 / 342 / 800; capacity.apply() can extend these with measured native limits. Extra ability IDs have no battle effect.",
    "Allocation space must come from reviewed/recycled regions; FF runs alone are never auto-approved.",
    "Item shop inventory, script gifts, Pickup and trainer held items have no reviewed write path and are refused.",
    "A move's effect/chance/target come from a native template; arbitrary new battle scripts are not generated.",
]


def load_blueprint(path=None, data=None):
    if (path is None) == (data is None):
        raise RomError("Provide exactly one of --file or --data")
    if path is not None:
        source = Path(path)
        if source.stat().st_size > 1024 * 1024:
            raise RomError("Blueprint exceeds 1 MiB")
        try:
            document = json.loads(source.read_text(encoding="utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise RomError(f"Invalid blueprint JSON: {error}") from error
    else:
        try:
            document = json.loads(data)
        except (TypeError, json.JSONDecodeError) as error:
            raise RomError(f"Invalid blueprint JSON: {error}") from error
    if not isinstance(document, dict):
        raise RomError("Blueprint must be a JSON object")
    if document.get("format", BLUEPRINT_FORMAT) != BLUEPRINT_FORMAT:
        raise RomError("Unsupported blueprint format")
    unknown = set(document) - {"format", *ORDER}
    if unknown:
        raise RomError(f"Unknown blueprint sections: {', '.join(sorted(unknown))}")
    for section in ORDER:
        if section in document and not isinstance(document[section], dict):
            raise RomError(f"Blueprint section {section} must be an object")
    return document


def _integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise RomError(f"{field} must be an integer in {minimum}..{maximum}")
    return value


def _check(project, blueprint, errors, warnings, actions):
    """Pure, read-only preflight. Returns the normalized per-section actions."""
    adapter = project.adapter
    managers = {"move": project.move_addition, "item": project.item_addition,
                "ability": project.ability_addition, "species": project.species_addition}
    for name, manager in managers.items():
        if name in blueprint and manager is None:
            errors.append(f"{name}: this ROM has no verified addition manager")
    if errors:
        return actions

    active = {name: getattr(managers[name], "active", False) for name in ORDER}
    # Validate references against the counts that will exist AFTER this blueprint
    # is applied, not the counts of the untouched project.
    from .capacity import current_counts
    state = current_counts(adapter.rom)
    bases = {"move": (938, "moves"), "item": (800, "items"),
             "ability": (342, "abilities"), "species": (1200, "species")}
    counts = {}
    for name, (base, key) in bases.items():
        extra = state[key] + (1 if name in blueprint and not active[name] else 0)
        counts[name] = base + extra
    # A section can be applied only once. An already-active section can still be
    # reconfigured via its related tables, so we record that separately.
    for name in ORDER:
        if name in blueprint and active[name]:
            warnings.append(f"{name} {NEW_IDS[name]} is already active; only editable fields are reconfigured")

    if "move" in blueprint:
        section = blueprint["move"]
        unknown = set(section) - (MOVE_EDITABLE | {"template"})
        if unknown:
            errors.append(f"move: unsupported fields {sorted(unknown)}; effect/chance/target are fixed by the native template")
        template = section.get("template")
        if type(template) is not int:
            errors.append("move.template is required and must be a native effect template ID")
        elif template not in managers["move"].templates:
            errors.append(f"move.template {template} is not a uniquely identifiable native effect template")
        elif active["move"] and template != managers["move"].template_id:
            errors.append(f"move 938 already uses template {managers['move'].template_id}; undo the addition before changing it")
        if not isinstance(section.get("name"), str) or not section["name"].strip():
            errors.append("move.name is required")
        for field, maximum in (("power", 255), ("type", 23), ("accuracy", 100), ("pp", 255),
                               ("flags", 255), ("category", 1)):
            if field in section:
                try:
                    _integer(section[field], f"move.{field}", 0, maximum)
                except RomError as error:
                    errors.append(str(error))
        if "priority" in section:
            try:
                _integer(section["priority"], "move.priority", -128, 127)
            except RomError as error:
                errors.append(str(error))
        if template == 163 and section.get("flags", 0x72) != 0x72:
            errors.append("move: template 163 (Aqua Cutter) requires flags 0x72")
        actions["move"] = {"template": template, "fields": {k: v for k, v in section.items() if k != "template"},
                           "already_active": active["move"]}

    if "item" in blueprint:
        section = blueprint["item"]
        unknown = set(section) - (ITEM_FIELDS | {"template", "acquisition"})
        if unknown:
            errors.append(f"item: unsupported fields {sorted(unknown)}")
        template = section.get("template", 181)
        if template not in native_catalog.VERIFIED_ITEM_TEMPLATES:
            errors.append(f"item.template {template} has no reviewed native behaviour; {native_catalog.UNVERIFIED_ITEM_TEMPLATES_NOTE}")
        if not isinstance(section.get("name"), str) or not section["name"].strip():
            errors.append("item.name is required")
        if "hold_effect" in section and (type(section["hold_effect"]) is not int or section["hold_effect"] not in (0, 24)):
            errors.append("item.hold_effect must be 0 or the verified template effect 24")
        acquisition = section.get("acquisition", {})
        if not isinstance(acquisition, dict):
            errors.append("item.acquisition must be an object")
        else:
            for key in set(acquisition) - ACQUISITION_SUPPORTED:
                path = native_catalog.ACQUISITION_PATHS.get(key)
                reason = path["reason"] if path else "unknown acquisition path"
                errors.append(f"item.acquisition.{key} is not implemented: {reason}")
            carriers = acquisition.get("wild_carriers", [])
            if not isinstance(carriers, list):
                errors.append("item.acquisition.wild_carriers must be a list")
            else:
                for row in carriers:
                    if not isinstance(row, dict) or set(row) != {"species", "slots"}:
                        errors.append("wild_carriers entries require species and slots")
                        continue
                    try:
                        _integer(row["species"], "wild_carriers.species", 1, counts["species"] - 1)
                        if row["species"] in (412,):
                            errors.append("wild_carriers.species 412 is an engine-reserved slot")
                        slots = row["slots"]
                        if not isinstance(slots, list) or len(slots) != 2:
                            raise RomError("wild_carriers.slots requires exactly two item IDs")
                        for value in slots:
                            _integer(value, "wild_carriers.slots", 0, counts["item"] - 1)
                    except RomError as error:
                        errors.append(str(error))
        actions["item"] = {"template": template,
                           "fields": {k: v for k, v in section.items() if k not in ("template", "acquisition")},
                           "carriers": acquisition.get("wild_carriers", []) if isinstance(acquisition, dict) else [],
                           "already_active": active["item"]}

    if "ability" in blueprint:
        section = blueprint["ability"]
        unknown = set(section) - ABILITY_FIELDS
        if unknown:
            errors.append(f"ability: unsupported fields {sorted(unknown)}")
        effect = section.get("effect", "earth_eater")
        if effect not in native_catalog.ABILITY_EFFECTS:
            errors.append(f"ability.effect {effect!r} has no native trigger implementation; "
                          f"see content-catalog --kind ability")
        absorb = section.get("absorb_type", 4)
        try:
            _integer(absorb, "ability.absorb_type", 0, 23)
        except RomError as error:
            errors.append(str(error))
        if active["ability"] and "absorb_type" in section and absorb != managers["ability"].active_absorb_type:
            errors.append("ability.absorb_type is compiled into the installed native hook; undo the addition before changing it")
        if not active["ability"] and absorb != 4 and "description" not in section:
            errors.append("ability: a non-Ground absorb_type requires an explicit description")
        actions["ability"] = {"fields": dict(section), "already_active": active["ability"]}

    if "species" in blueprint:
        section = blueprint["species"]
        unknown = set(section) - (SPECIES_DIRECT | SPECIES_RELATED)
        if unknown:
            errors.append(f"species: unsupported fields {sorted(unknown)}")
        if not isinstance(section.get("name"), str) or not section["name"].strip():
            errors.append("species.name is required")
        stats = section.get("stats")
        if stats is not None and (not isinstance(stats, list) or len(stats) != 6
                                  or any(type(v) is not int or not 0 <= v <= 255 for v in stats)):
            errors.append("species.stats requires six values in HP/Atk/Def/Speed/SpAtk/SpDef order")
        for key, count, maximum in (("types", 2, 23), ("abilities", 3, counts["ability"] - 1),
                                   ("items", 2, counts["item"] - 1), ("egg_groups", 2, 15)):
            if key in section:
                value = section[key]
                if not isinstance(value, list) or len(value) != count or any(type(v) is not int or not 0 <= v <= maximum for v in value):
                    errors.append(f"species.{key} requires {count} IDs in 0..{maximum}")
        evolution = section.get("evolutions", [])
        if not isinstance(evolution, list) or len(evolution) > 5:
            errors.append("species.evolutions requires at most 5 native slots")
        else:
            for row in evolution:
                if not isinstance(row, dict) or set(row) != {"method", "qualifier", "parameter", "target", "auxiliary"}:
                    errors.append("each evolution needs method, qualifier, parameter, target and auxiliary")
                    continue
                if row["method"] not in (*range(35), *range(250, 256)):
                    errors.append(f"evolution method {row['method']} is not documented for this engine")
                try:
                    _integer(row["target"], "evolution.target", 0, counts["species"] - 1)
                except RomError as error:
                    errors.append(str(error))
        levels = section.get("level_up", [])
        if not isinstance(levels, list) or len(levels) > 127:
            errors.append("species.level_up requires at most 127 entries")
        else:
            for row in levels:
                if not isinstance(row, dict) or set(row) != {"move", "level"}:
                    errors.append("level_up entries require move and level")
                    continue
                try:
                    _integer(row["move"], "level_up.move", 1, counts["move"] - 1)
                    _integer(row["level"], "level_up.level", 0, 100)
                except RomError as error:
                    errors.append(str(error))
        eggs = section.get("egg_moves", [])
        if not isinstance(eggs, list) or len(eggs) > EGG_MOVE_LIMIT:
            errors.append(f"species.egg_moves supports at most the native {EGG_MOVE_LIMIT}-move buffer")
        else:
            for move in eggs:
                try:
                    _integer(move, "egg_moves", 1, counts["move"] - 1)
                except RomError as error:
                    errors.append(str(error))
        for key, size in (("tm", 128), ("tutor", 127)):
            if key in section:
                value = section[key]
                if isinstance(value, list):
                    if len(value) != size or any(type(v) is not bool for v in value):
                        errors.append(f"species.{key} requires {size} booleans")
                elif isinstance(value, dict):
                    if set(value) - {"enable", "disable"}:
                        errors.append(f"species.{key} object supports only enable/disable")
                    for group in ("enable", "disable"):
                        for bit in value.get(group, []):
                            try:
                                _integer(bit, f"{key}.{group}", 0, size - 1)
                            except RomError as error:
                                errors.append(str(error))
                else:
                    errors.append(f"species.{key} must be a full boolean list or an enable/disable object")
        for key, size in (("tm_moves", 128), ("tutor_moves", 127)):
            if key in section:
                if not isinstance(section[key], dict):
                    errors.append(f"species.{key} must be a slot->move object")
                else:
                    for slot, move in section[key].items():
                        try:
                            _integer(int(slot), f"{key} slot", 0, size - 1)
                            _integer(move, f"{key} move", 1, counts["move"] - 1)
                        except (RomError, ValueError) as error:
                            errors.append(str(error))
                    warnings.append(f"species.{key} is a global move directory: changing a slot changes that machine/tutor for every species")
        actions["species"] = {"direct": {k: v for k, v in section.items() if k in SPECIES_DIRECT},
                              "related": {k: v for k, v in section.items() if k in SPECIES_RELATED},
                              "already_active": active["species"]}
    return actions


def plan(project, blueprint):
    """Read-only preflight: normalizes actions and reports every blocker."""
    blueprint = load_blueprint(data=json.dumps(blueprint, ensure_ascii=False)) if isinstance(blueprint, dict) else blueprint
    errors, warnings, actions = [], [], {}
    normalized = _check(project, blueprint, errors, warnings, actions)
    size = 0
    for name in ORDER:
        if name in normalized and not normalized[name].get("already_active"):
            manager = getattr(project, f"{name}_addition")
            size += manager.prepare().get("allocation_bytes", 0)
    warnings.append("Exact allocation size also depends on text lengths, level-up copy-on-write and egg-table growth.")
    return {"format": BLUEPRINT_FORMAT, "source_sha256": project.rom.sha256,
            "new_ids": NEW_IDS, "status": "blocked" if errors else "ready",
            "sections": list(normalized), "actions": normalized,
            "estimated_allocation_bytes": size,
            "requires_approved_arena": bool(normalized),
            "errors": errors, "warnings": warnings,
            "limitations": LIMITATIONS}


def _compatible_rows(project, value, table):
    """Expand an enable/disable object against the current 128/127-bit row."""
    rows = project.adapter.get_record(table, NEW_IDS["species"])["compatible"].copy()
    for bit in value.get("enable", []):
        rows[bit] = True
    for bit in value.get("disable", []):
        rows[bit] = False
    return rows


def apply(project, blueprint):
    """Apply every section in one atomic transaction; nothing is written on failure."""
    preflight = plan(project, blueprint)
    if preflight["errors"]:
        raise RomError("Blueprint blocked: " + "; ".join(preflight["errors"][:5]))
    actions = preflight["actions"]
    adapter = project.adapter
    history_before = len(project.rom.history)
    with project.rom.transaction("Apply verified content blueprint"):
        if "move" in actions and not actions["move"]["already_active"]:
            project.add_move(actions["move"]["template"], actions["move"]["fields"])
        if "item" in actions and not actions["item"]["already_active"]:
            project.add_item(actions["item"]["template"], actions["item"]["fields"])
        if "ability" in actions and not actions["ability"]["already_active"]:
            project.add_ability(actions["ability"]["fields"])
        if "species" in actions and not actions["species"]["already_active"]:
            project.add_species(actions["species"]["direct"])

        for name, table in (("move", "moves"), ("item", "items")):
            if name in actions and actions[name]["already_active"]:
                fields = actions[name]["fields"]
                if fields:
                    adapter.update_record(table, NEW_IDS[name], fields)
        if "ability" in actions and actions["ability"]["already_active"]:
            fields = {k: v for k, v in actions["ability"]["fields"].items() if k in ("name", "description")}
            if fields:
                adapter.update_record("abilities", NEW_IDS["ability"], fields)
        # An already-active species is still an editable record. Ignoring these
        # fields made a second blueprint look applied while the ROM kept the
        # first species' data.
        if "species" in actions and actions["species"]["already_active"] and actions["species"]["direct"]:
            adapter.update_record("species", NEW_IDS["species"], actions["species"]["direct"])

        species = actions.get("species")
        if species:
            related = species["related"]
            if "evolutions" in related:
                adapter.update_record("evolutions", NEW_IDS["species"], {"evolutions": related["evolutions"]})
            if "level_up" in related:
                adapter.update_record("level_up", NEW_IDS["species"], {"moves": related["level_up"]})
            if "egg_moves" in related:
                adapter.update_record("egg", NEW_IDS["species"], {"moves": related["egg_moves"]})
            for key, table in (("tm", "tm"), ("tutor", "tutor")):
                if key in related:
                    value = related[key]
                    rows = _compatible_rows(project, value, table) if isinstance(value, dict) else list(value)
                    adapter.update_record(table, NEW_IDS["species"], {"compatible": rows})
            for key, table in (("tm_moves", "tm_moves"), ("tutor_moves", "tutor_moves")):
                for slot, move in related.get(key, {}).items():
                    adapter.update_record(table, int(slot), {"move": move})

        for row in actions.get("item", {}).get("carriers", []):
            adapter.update_record("species", row["species"], {"items": list(row["slots"])})

        errors = [issue["message"] for issue in project.validate() if issue["severity"] == "error"]
        if errors:
            raise RomError("Applied content fails validation: " + "; ".join(errors[:5]))
    # RomImage silently drops a transaction with no byte changes. Reporting the
    # previous transaction's label in that case would claim a write that never
    # happened, so refuse the no-op explicitly.
    if len(project.rom.history) == history_before:
        raise RomError("Blueprint produced no ROM changes; all requested fields already match the current records. "
                       "Nothing was applied and no journal entry was saved.")
    return {"applied": list(actions), "new_ids": NEW_IDS,
            "transaction": project.rom.history[-1].label,
            "validation_errors": 0}


EMPTY_EVOLUTION = {"method": 0, "qualifier": 0, "parameter": 0, "target": 0, "auxiliary": 0}


def _padded_evolutions(rows):
    """The native table always returns all 5 slots, including empty ones."""
    result = [dict(row) for row in rows]
    while len(result) < 5:
        result.append(dict(EMPTY_EVOLUTION))
    return result


def _check_row(report, category, name, expected, actual, evidence, optional=False):
    if expected is None:
        report["checks"].append({"category": category, "name": name, "status": "skipped",
                                "actual": actual, "evidence": evidence})
        return
    report["checks"].append({"category": category, "name": name,
                             "status": "pass" if expected == actual else "fail",
                             "expected": expected, "actual": actual, "evidence": evidence})


def verify(project, blueprint=None):
    """Read-only verification of actual ROM bytes against the blueprint or structure."""
    adapter = project.adapter
    blueprint = blueprint or {}
    report = {"format": "gba-content-verification-1",
              "source_sha256": project.rom.sha256,
              "working_sha256": hashlib.sha256(bytes(project.rom.data)).hexdigest(),
              "new_ids": NEW_IDS, "checks": [], "limitations": LIMITATIONS,
              "emulator_verified": False}
    active = {name: getattr(getattr(project, f"{name}_addition"), "active", False) for name in ORDER}
    report["active"] = active

    for name in ORDER:
        _check_row(report, "presence", f"{name}.active",
                   True if name in blueprint else None, active[name],
                   f"verified addition manager {name}")

    if active["move"]:
        record = adapter.get_record("moves", NEW_IDS["move"])
        manager = project.move_addition
        want = blueprint.get("move", {})
        for field in ("name", "power", "type", "accuracy", "pp", "priority", "flags", "category", "description"):
            _check_row(report, "move", field, want.get(field), record[field],
                       f"0x{adapter.move_offset('stats') + NEW_IDS['move'] * 12:X} + move names/description tables")
        _check_row(report, "move", "native_effect_template", want.get("template"),
                   manager.template_id, "preserved effect/chance/target bytes + animation pointer")
        template = manager.templates.get(manager.template_id, {})
        for field in ("effect", "chance", "target"):
            _check_row(report, "move", f"{field}_from_template", template.get(field),
                       record[field], "native effect fingerprint")
        _check_row(report, "move", "template_is_unique", True, manager.template_id in manager.templates,
                   "ROM-derived identifiable template set")
    else:
        _check_row(report, "move", "record", None, "not active", "no new move")

    if active["ability"]:
        record = adapter.get_record("abilities", NEW_IDS["ability"])
        want = blueprint.get("ability", {})
        _check_row(report, "ability", "name", want.get("name"), record["name"],
                   f"0x{adapter.ability_offset('names') + NEW_IDS['ability'] * 13:X}")
        _check_row(report, "ability", "description", want.get("description"), record["description"],
                   f"0x{adapter.ability_offset('descriptions') + NEW_IDS['ability'] * 4:X}")
        _check_row(report, "ability", "effect", want.get("effect", "earth_eater") if want else None,
                   "earth_eater" if project.ability_addition.validate() == [] else "invalid",
                   "verified native trigger registry")
        _check_row(report, "ability", "absorb_type", want.get("absorb_type"),
                   project.ability_addition.active_absorb_type,
                   "0x1D4672C hook -> generated Thumb cmp r0,#imm at code+16")
        _check_row(report, "ability", "machine_code_matches", True,
                   project.ability_addition.validate() == [], "88-byte generated stub byte comparison")
    else:
        _check_row(report, "ability", "record", None, "not active", "no new ability")

    if active["item"]:
        record = adapter.get_record("items", NEW_IDS["item"])
        want = blueprint.get("item", {})
        for field in ("name", "price", "hold_param", "description"):
            _check_row(report, "item", field, want.get(field), record[field],
                       f"0x{native_catalog.ITEMS + NEW_IDS['item'] * native_catalog.ITEM_STRIDE:X}")
        _check_row(report, "item", "hold_effect_native_template",
                   want.get("hold_effect", 24) if "item" in blueprint else None, record["hold_effect"],
                   "0 is no held effect; 24 is the verified template-181 effect")
        _check_row(report, "item", "icon_table_relocated", True,
                   project.item_addition.validate() == [], "both native icon pointers + 801 copied entries")
        for row in want.get("acquisition", {}).get("wild_carriers", []):
            _check_row(report, "acquisition", f"wild_carrier[{row['species']}]", list(row["slots"]),
                       adapter.get_record("species", row["species"])["items"],
                       f"0x{adapter.species_offset('species') + row['species'] * 28 + 12:X}")
    else:
        _check_row(report, "item", "record", None, "not active", "no new item")

    if active["species"]:
        index = NEW_IDS["species"]
        record = adapter.get_record("species", index)
        want = blueprint.get("species", {})
        for field in sorted(SPECIES_DIRECT):
            _check_row(report, "species", field, want.get(field), record[field],
                       f"0x{adapter.species_offset('species') + index * 28:X}, names/abilities auxiliary tables")
        related = want.get("evolutions")
        _check_row(report, "species", "evolutions",
                   _padded_evolutions(related) if related is not None else None,
                   adapter.get_record("evolutions", index)["evolutions"],
                   f"0x{adapter.species_offset('evolutions') + index * 40:X}")
        _check_row(report, "species", "level_up", want.get("level_up"),
                   adapter.get_record("level_up", index)["moves"],
                   f"0x{adapter.species_offset('level_up') + index * 4:X} -> copy-on-write payload")
        _check_row(report, "species", "egg_moves", want.get("egg_moves"),
                   adapter.get_record("egg", index)["moves"],
                   f"0x{adapter.egg_offset:X} native {EGG_MOVE_LIMIT}-move buffer")
        for key, table in (("tm", "tm"), ("tutor", "tutor")):
            expected = want.get(key)
            if isinstance(expected, dict):
                expected = _compatible_rows(project, expected, table)
            _check_row(report, "species", key, expected,
                       adapter.get_record(table, index)["compatible"],
                       f"0x{adapter.species_offset(table) + index * 16:X}")
        for table in ("tm_moves", "tutor_moves"):
            slots = want.get(table, {})
            if not isinstance(slots, dict):
                raise RomError(f"species.{table} must be a slot->move object")
            for slot, move in slots.items():
                _check_row(report, "species", f"{table}[{slot}]", move,
                           adapter.get_record(table, int(slot))["move"], "global teaching move table")
        _check_row(report, "species", "table_count",
                   1200 + project.species_addition.new_id_count, adapter.species_count,
                   "19 relocated native tables + 4 verified count endpoints + capacity")
    else:
        _check_row(report, "species", "record", None, "not active", "no new species")

    # Cross-table structural compatibility, independent of any blueprint.
    errors = [issue["message"] for issue in project.validate() if issue["severity"] == "error"]
    _check_row(report, "project", "validation_errors", [], errors,
               "rom + adapter + resources + cries + four addition managers + journal")
    _check_row(report, "project", "base_backup_fingerprint", project.rom.sha256,
               hashlib.sha256((project.directory / "base.gba").read_bytes()).hexdigest(),
               "base.gba SHA-256 equals source SHA-256")
    violations = []
    if active["species"]:
        species = adapter.get_record("species", NEW_IDS["species"])
        violations += [f"ability {v}" for v in species["abilities"] if v >= adapter.ability_count]
        violations += [f"item {v}" for v in species["items"] if v >= adapter.tables["items"]["count"]]
        for table in ("level_up", "egg"):
            rows = adapter.get_record(table, NEW_IDS["species"])["moves"]
            entries = [r["move"] for r in rows] if table == "level_up" else rows
            violations += [f"{table} move {v}" for v in entries if v >= adapter.move_count]
        for row in adapter.get_record("evolutions", NEW_IDS["species"])["evolutions"]:
            if row["target"] >= adapter.species_count:
                violations.append(f"evolution target {row['target']}")
    _check_row(report, "project", "cross_table_id_ranges", [], violations,
               "every new reference ID must resolve inside its native table count")

    report["summary"] = {
        "total": len(report["checks"]),
        "passed": sum(1 for c in report["checks"] if c["status"] == "pass"),
        "failed": sum(1 for c in report["checks"] if c["status"] == "fail"),
        "skipped": sum(1 for c in report["checks"] if c["status"] == "skipped"),
    }
    report["status"] = "pass" if report["summary"]["failed"] == 0 else "fail"
    return report
