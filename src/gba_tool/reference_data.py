"""Offline factual reference packs, with explicit target-game symbol resolution.

The pack is evidence, never an executable description of this ROM. Every number
that is written into the game must be resolved here against the real UE55
adapter: type IDs, ability IDs, evolution method/target and the single verified
item template. Entries whose effect has no reviewed native implementation stay
read-only; a JSON flag cannot certify a battle script that does not exist here.
"""

import copy
import json
from pathlib import Path
import re

from .adapters import ULTIMATE_SHA256, _number
from .rom import RomError


DEFAULT_PACK = Path(__file__).with_name("data") / "scarlet_violet.json"
# These are UE55 values read back from native species records, not the newer
# upstream enum (which starts TYPE_NONE=0). 9 is the unused ??? slot.
UE55_TYPES = {"NORMAL": 0, "FIGHTING": 1, "FLYING": 2, "POISON": 3, "GROUND": 4,
              "ROCK": 5, "BUG": 6, "GHOST": 7, "STEEL": 8, "FIRE": 10, "WATER": 11,
              "GRASS": 12, "ELECTRIC": 13, "PSYCHIC": 14, "ICE": 15, "DRAGON": 16,
              "DARK": 17, "FAIRY": 23}
# Slot 9 is the unused ??? type; 23 is FAIRY, verified from native records of
# species 35/39/173 (皮皮/胖丁/皮宝宝). 18..22 are not assigned in this game.
# Verified from native records: species 1/4/7 evolve at level 16 with method 4,
# the trigger level in `parameter` and the internal species ID in `target`.
UE55_EVOLUTION_METHODS = {"EVO_LEVEL": 4}
# Evolution methods the pinned source uses, recorded as read-only facts. Only
# UE55_EVOLUTION_METHODS above has a reviewed native row in this ROM; the rest
# must never be written as a guessed engine condition.
REFERENCE_EVOLUTION_METHODS = frozenset({"EVO_LEVEL", "EVO_LEVEL_BATTLE_ONLY", "EVO_ITEM"})
VERIFIED_ITEM_TEMPLATE = 181
TABLES = ("species", "moves", "abilities", "items")
SECTION_TO_TABLE = {"move": "moves", "moves": "moves",
                    "item": "items", "items": "items",
                    "ability": "abilities", "abilities": "abilities",
                    "species": "species"}
BLUEPRINT_FORMAT = "gba-content-blueprint-1"


def load_reference_pack(path=None):
    path = DEFAULT_PACK if path is None else Path(path)
    if path.stat().st_size > 1024 * 1024:
        raise RomError("Reference pack exceeds 1 MiB")
    try:
        pack = json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise RomError(f"Invalid reference pack JSON: {error}") from error
    validate_reference_pack(pack)
    return pack


def validate_reference_pack(pack):
    if not isinstance(pack, dict) or pack.get("format") != "gba-reference-pack-1" or pack.get("generation") != 9:
        raise RomError("Unsupported reference pack format or generation")
    source = pack.get("source")
    if (not isinstance(source, dict) or not isinstance(source.get("repository"), str)
            or not source["repository"].startswith("https://github.com/")
            or not isinstance(source.get("commit"), str) or re.fullmatch(r"[0-9a-f]{40}", source["commit"]) is None):
        raise RomError("Reference pack requires a repository and pinned 40-character commit")
    for table in TABLES:
        rows = pack.get(table, [])
        if not isinstance(rows, list) or len(rows) > 2048:
            raise RomError("Reference entries must be bounded lists")
        seen = set()
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get("key"), str)
                    or re.fullmatch(r"[a-z][a-z0-9_]*", row["key"]) is None
                    or row["key"] in seen or not isinstance(row.get("name"), str) or not row["name"].strip()
                    or not isinstance(row.get("source_symbol"), str)):
                raise RomError("Reference entries require unique keys, names and source symbols")
            seen.add(row["key"])
            for label in ("english_name", "source_description", "effect_description"):
                if label in row and (not isinstance(row[label], str) or not row[label].strip()):
                    raise RomError(f"Reference {label} must be a nonempty string")
            if table == "species":
                _validate_species(row)
            elif table == "moves":
                _validate_move(row)
            elif table == "abilities":
                _validate_ability(row)
            else:
                _validate_item(row)
    return []


def _validate_species(row):
    _number(row.get("national_dex"), 1025, "reference national dex", 906)
    fields = row.get("fields")
    allowed = {"stats", "catch_rate", "exp_yield", "ev_yield", "gender_ratio",
               "egg_cycles", "friendship", "growth", "egg_groups"}
    if not isinstance(fields, dict) or set(fields) - allowed:
        raise RomError("Species reference contains unsupported fixed fields")
    stats = fields.get("stats")
    if not isinstance(stats, list) or len(stats) != 6:
        raise RomError("Reference species require six base stats in HP/Atk/Def/Speed/SpAtk/SpDef order")
    for value in stats:
        _number(value, 255, "reference base stat", 1)
    for field, maximum in (("catch_rate", 255), ("exp_yield", 255), ("ev_yield", 65535),
                           ("gender_ratio", 255), ("egg_cycles", 255), ("friendship", 255), ("growth", 5)):
        if field in fields:
            _number(fields[field], maximum, field)
    if "source_exp_yield" in row:
        _number(row["source_exp_yield"], 65535, "reference source exp yield")
        if row["source_exp_yield"] < fields.get("exp_yield", 0):
            raise RomError("Reference source exp yield cannot be below the capped engine field")
    if "source_friendship" in row:
        raw = row["source_friendship"]
        if isinstance(raw, str):
            if not raw.strip():
                raise RomError("Reference source friendship macro must be nonempty")
        else:
            _number(raw, 255, "reference source friendship")
            if raw != fields.get("friendship"):
                raise RomError("Reference source friendship must match the engine field")
    groups = fields.get("egg_groups")
    if not isinstance(groups, list) or len(groups) != 2:
        raise RomError("Reference egg groups require two numeric groups")
    for group in groups:
        _number(group, 15, "reference egg group")
    if (not isinstance(row.get("type_names"), list) or len(row["type_names"]) != 2
            or any(not isinstance(name, str) or name not in UE55_TYPES for name in row["type_names"])
            or not isinstance(row.get("ability_names"), list) or len(row["ability_names"]) != 3
            or any(name is not None and not isinstance(name, str) for name in row["ability_names"])):
        raise RomError("Reference types and abilities require reviewed symbolic names")
    evolution = row.get("evolution_reference")
    if evolution is not None:
        allowed_evolution = {"method", "level", "target_key", "target_symbol",
                             "target_national_dex", "conditions", "item"}
        method = evolution.get("method", "EVO_LEVEL") if isinstance(evolution, dict) else None
        if (not isinstance(evolution, dict) or set(evolution) - allowed_evolution
                or not isinstance(evolution.get("target_symbol"), str)
                or method not in REFERENCE_EVOLUTION_METHODS):
            raise RomError("Reference evolution requires a reviewed method and target symbol")
        conditions = evolution.get("conditions")
        if conditions is not None and (not isinstance(conditions, list) or not conditions
                                       or any(not isinstance(item, str) or not item.strip()
                                              for item in conditions)):
            raise RomError("Reference evolution conditions must be nonempty symbolic strings")
        if method == "EVO_LEVEL" and not conditions:
            _number(evolution.get("level"), 100, "reference evolution level")
        elif "level" in evolution:
            _number(evolution["level"], 100, "reference evolution level", 0)
        if "item" in evolution and (not isinstance(evolution["item"], str)
                                     or not evolution["item"].strip()):
            raise RomError("Reference evolution item must be a nonempty symbolic name")
        if "target_national_dex" in evolution:
            _number(evolution["target_national_dex"], 1025, "reference evolution dex", 906)
        if "target_key" in evolution and (not isinstance(evolution["target_key"], str)
                                          or re.fullmatch(r"[a-z][a-z0-9_]*", evolution["target_key"]) is None):
            raise RomError("Reference evolution target key is malformed")


def _validate_move(row):
    fields = row.get("fields")
    if not isinstance(fields, dict) or set(fields) - {"power", "accuracy", "pp", "priority"}:
        raise RomError("Move reference contains unsupported fixed fields")
    for key, maximum, minimum in (("power", 255, 0), ("accuracy", 100, 0), ("pp", 255, 1), ("priority", 127, -128)):
        _number(fields.get(key), maximum, key, minimum)
    if (not isinstance(row.get("reference_effect"), str)
            or not isinstance(row.get("type_name"), str) or row["type_name"] not in UE55_TYPES
            or not isinstance(row.get("category_name"), str)
            or row["category_name"] not in ("PHYSICAL", "SPECIAL", "STATUS")):
        raise RomError("Move reference requires a symbolic effect, type and category")
    mapping = row.get("effect_mapping")
    if not isinstance(mapping, dict) or type(row.get("needs_native")) is not bool:
        raise RomError("Move reference requires explicit effect mapping and native requirements")
    if "template_id" in mapping and mapping["template_id"] is not None:
        _number(mapping["template_id"], 937, "reference move template")
    if "extra_mechanics" in row and (not isinstance(row["extra_mechanics"], list)
                                     or any(not isinstance(item, str) for item in row["extra_mechanics"])):
        raise RomError("Reference extra mechanics must be a list of strings")


def _validate_ability(row):
    if type(row.get("needs_native")) is not bool or not isinstance(row.get("rule"), str) or not row["rule"].strip():
        raise RomError("Ability reference requires a rule and explicit native requirements")
    if "native_effect" in row and not isinstance(row["native_effect"], str):
        raise RomError("Ability native effect must be a symbolic name")


def _validate_item(row):
    for label in ("english_name", "source_symbol", "use", "source_description", "source_hold_effect"):
        if not isinstance(row.get(label), str) or not row[label].strip():
            raise RomError(f"Item reference requires {label}")
    _number(row.get("source_enum_id"), 65535, "reference item enum")
    _number(row.get("price"), 65535, "reference item price")
    if type(row.get("needs_native")) is not bool or not row["needs_native"]:
        raise RomError("Item reference must stay marked as requiring native behavior")
    mapping = row.get("effect_mapping")
    if (not isinstance(mapping, dict) or mapping.get("supported") is not False
            or not isinstance(mapping.get("missing"), list)):
        raise RomError("Item reference effects cannot be certified by JSON")
    acquisition = row.get("acquisition")
    if (not isinstance(acquisition, dict) or acquisition.get("target_path") != "wild_carried_item"
            or type(acquisition.get("target_implemented")) is not bool
            or not isinstance(acquisition.get("reference_note"), str)
            or (acquisition.get("reference") is not None and not isinstance(acquisition["reference"], str))):
        raise RomError("Item reference requires the reviewed target acquisition path")


def _target_name(pack, evolution):
    key = evolution.get("target_key")
    matches = [row for row in pack.get("species", [])
               if row["key"] == key or (key is None and row["source_symbol"] == evolution["target_symbol"])]
    return matches[0]["name"] if len(matches) == 1 else None


def _native_evolution_row(template, target):
    return {**template, "target": target}


def _evolution_plan(adapter, row, pack, override=None):
    """Resolve a reference evolution to an engine row only when the target exists.

    `override` is an explicitly supplied, already-existing UE55 species ID. It is
    never inferred: a Scarlet/Violet evolution target cannot be created in this
    engine, so writing one would otherwise be a fabricated internal ID.
    """
    evolution = row.get("evolution_reference")
    if evolution is None:
        return {"status": "none", "rows": [], "reference": None,
                "native_row_template": None, "target_is_reference_chain": False,
                "reason": "最终形态或未提供进化条件"}
    method = evolution.get("method", "EVO_LEVEL")
    conditions = list(evolution.get("conditions", []))
    reference = {"method": method, "level": evolution.get("level"),
                 "target_symbol": evolution["target_symbol"],
                 "target_national_dex": evolution.get("target_national_dex"),
                 "native_method": UE55_EVOLUTION_METHODS.get(method),
                 "conditions": conditions, "item": evolution.get("item")}
    # Only a plain EVO_LEVEL has a reviewed native row (method 4, level in
    # `parameter`). Item, battle-only and conditional evolutions have no
    # verified trigger here; writing a guessed row would create a fake
    # level-0 / always-on evolution, so they stay read-only even with an
    # explicitly supplied target species.
    if method not in UE55_EVOLUTION_METHODS or conditions or "item" in evolution:
        if method not in UE55_EVOLUTION_METHODS:
            reason = f"来源进化方式 {method} 在本 ROM 未核实原生触发行，只作为只读资料，不写入进化表。"
        elif conditions:
            reason = (f"来源进化带条件 {conditions}；本 ROM 只核实了无条件的等级进化行，"
                      "写入会造出 0 级/无条件错误进化，因此不写入进化表。")
        else:
            reason = f"道具进化（{evolution.get('item')}）未核实本 ROM 的道具触发路径，不写入进化表。"
        return {"status": "deferred", "rows": [], "reference": reference,
                "native_row_template": None, "target_is_reference_chain": False,
                "reason": reason}
    template = {"method": reference["native_method"], "qualifier": 0,
                "parameter": reference["level"], "target": None, "auxiliary": 0}
    if override is not None:
        count = getattr(adapter, "species_count", 1200)
        if type(override) is not int or not 1 <= override < count or override in (0, 412):
            raise RomError(f"evolution_target must be an existing UE55 species ID in 1..{count - 1} (0/412 are reserved)")
        found = [entry["id"] for entry in adapter.records("species") if entry["id"] == override]
        if len(found) != 1:
            raise RomError(f"evolution_target {override} is not an existing species in this project")
        return {"status": "resolved_explicit", "rows": [_native_evolution_row(template, override)],
                "reference": reference, "native_row_template": template,
                "target_is_reference_chain": False,
                "reason": f"用户显式指定本 ROM 已存在物种 {override} 为进化目标；它不是资料包中的朱紫进化形态。"}
    name = _target_name(pack, evolution)
    if name is None:
        return {"status": "deferred", "rows": [], "reference": reference,
                "native_row_template": template, "target_is_reference_chain": False,
                "reason": "进化目标不在资料包中，无法解析为本 ROM 内部编号"}
    found = [entry["id"] for entry in adapter.records("species") if entry["name"] == name]
    if len(found) != 1:
        return {"status": "deferred", "rows": [], "reference": reference,
                "native_row_template": template, "target_is_reference_chain": False,
                "reason": f"目标 {name} 尚未在当前项目中建立（或同名不唯一）；本引擎只有一个新物种编号"}
    return {"status": "resolved", "rows": [_native_evolution_row(template, found[0])], "reference": reference,
            "native_row_template": template, "target_is_reference_chain": True,
            "reason": f"目标 {name} 已解析为内部编号 {found[0]}"}


def prepare_reference(adapter, table, key, pack=None, *, evolution_target=None):
    """Resolve names against this project; never reinterpret reference numbers as IDs."""
    pack = load_reference_pack() if pack is None else pack
    validate_reference_pack(pack)
    if table not in TABLES:
        raise RomError("Reference table must be species, moves, abilities or items")
    matches = [row for row in pack.get(table, []) if row["key"] == key]
    if len(matches) != 1:
        raise RomError("Reference key does not exist")
    if getattr(adapter, "id", None) != "ultimate-emerald-55" or adapter.rom.sha256 != ULTIMATE_SHA256:
        raise RomError("Reference symbol mapping is verified only for the UE55 source")
    row = matches[0]
    existing = [entry["id"] for entry in adapter.records(table) if entry["name"] == row["name"]]
    plan = {"table": table, "key": key, "name": row["name"], "source": copy.deepcopy(pack["source"]),
            "existing_ids": existing, "fields": {}, "can_import": False,
            "needs_native": row.get("needs_native", False), "notes": copy.deepcopy(row.get("notes", []))}
    if "effect_description" in row:
        plan["effect_description"] = row["effect_description"]
    if table == "species":
        fields = copy.deepcopy(row["fields"])
        fields["types"] = [UE55_TYPES[name] for name in row["type_names"]]
        catalog = adapter.records("abilities")
        abilities = []
        for name in row["ability_names"]:
            if name is None:
                if not abilities:
                    raise RomError("The first reference ability must exist")
                abilities.append(abilities[0])
                continue
            found = [entry["id"] for entry in catalog if entry["name"] == name]
            if len(found) != 1:
                raise RomError(f"Reference ability {name} is absent or ambiguous in this ROM")
            abilities.append(found[0])
        fields.update(name=row["name"], abilities=abilities)
        evolution = _evolution_plan(adapter, row, pack, override=evolution_target)
        occupied = bool(getattr(getattr(adapter, "species_addition", None), "active", False))
        plan.update(fields=fields, national_dex_reference=row["national_dex"],
                    evolution=evolution, slot_occupied=occupied and not existing,
                    can_import=not existing and not occupied, needs_native=False)
        if occupied and not existing:
            plan["notes"].append("本 ROM 的新物种编号 1200 已被本项目占用；请先撤销现有新增，或用统一配置修改该记录。")
    elif table == "moves":
        plan["fields"] = {"name": row["name"], **row["fields"]}
        plan["effect_mapping"] = copy.deepcopy(row["effect_mapping"])
        plan["type_name"] = row["type_name"]
        plan["category_name"] = row["category_name"]
        # Only the reviewed key+symbol pair may reach the real addition manager.
        # A custom JSON cannot switch an unimplemented effect into a real one.
        if key == "aqua_cutter" and row["source_symbol"] == "MOVE_AQUA_CUTTER":
            plan["fields"].update(type=UE55_TYPES["WATER"], category=0, flags=0x72,
                                  description="用高压水刃劈斩，容易击中要害。")
            plan.update(action="add_move", template_id=163, needs_native=False, can_import=not existing)
        else:
            plan["needs_native"] = True
            plan["notes"].append("Reference move mechanics require a reviewed target-engine mapping before import.")
    elif table == "abilities":
        plan["rule"] = row["rule"]
        if existing:
            if len(existing) != 1:
                raise RomError("Reference ability name is ambiguous in this ROM")
            plan.update(action="reuse", needs_native=False, can_import=True)
        elif key == "earth_eater" and row["source_symbol"] == "ABILITY_EARTH_EATER":
            from .ability_addition import DEFAULT_DESCRIPTION
            plan.update(action="add_ability", needs_native=False, can_import=True,
                        fields={"name": row["name"], "description": DEFAULT_DESCRIPTION, "effect": "earth_eater"})
        else:
            plan["needs_native"] = True
    else:
        plan.update(use=row["use"], price=row["price"], acquisition=copy.deepcopy(row["acquisition"]),
                    action="add_item_placeholder", can_import=False, needs_native=True,
                    placeholder={"template_id": VERIFIED_ITEM_TEMPLATE,
                                 "native_template_name": "强制锻炼器",
                                 "native_hold_effect": 0,
                                 "fields": {"name": row["name"], "description": "效果待实现",
                                            "price": row["price"], "hold_param": 0, "hold_effect": 0},
                                 "reason": "仅写入名称与价格；携带效果清零，朱紫道具效果尚未实现"})
        plan["notes"].append("本条目的原生携带效果未实现；只有显式确认占位导入时才写入道具 800。")
    return plan


def import_reference(project, table, key, pack=None, *, placeholder=False, evolution_target=None):
    plan = prepare_reference(project.adapter, table, key, pack, evolution_target=evolution_target)
    if plan["existing_ids"]:
        if table == "abilities" and plan.get("action") == "reuse":
            return plan["existing_ids"][0]
        raise RomError(f"Reference already exists as IDs {plan['existing_ids']}; select that record")
    if table == "items":
        if not placeholder:
            raise RomError("Item reference has no native hold effect implementation; an explicit placeholder opt-in is required")
        return project.add_item(plan["placeholder"]["template_id"], plan["placeholder"]["fields"])
    if table == "species" and plan.get("slot_occupied"):
        raise RomError("物种编号 1200 已被本项目的其他新增占用；请先撤销该新增，或用统一配置修改现有记录。")
    if not plan["can_import"] or plan["needs_native"]:
        raise RomError("Reference requires reviewed native behavior; names and numeric fields alone cannot implement it")
    if table == "species":
        with project.rom.transaction(f"Import reference species {key}"):
            record = project.add_species(plan["fields"])
            index = record["id"]
            project.adapter.update_record("evolutions", index, {"evolutions": plan["evolution"]["rows"]})
            project.adapter.update_record("level_up", index, {"moves": []})
            project.adapter.update_record("tm", index, {"compatible": [False] * 128})
            project.adapter.update_record("tutor", index, {"compatible": [False] * 127})
            errors = [issue for issue in project.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("Imported reference species fails validation: " + str(errors[:3]))
        return project.adapter.get_record("species", index)
    if table == "abilities" and plan.get("action") == "add_ability":
        return project.add_ability(plan["fields"])
    if table == "moves" and plan.get("action") == "add_move":
        return project.add_move(plan["template_id"], plan["fields"])
    raise RomError("No reviewed reference importer for this table")


def reference_catalog(pack=None):
    """Read-only overview of every reference entry and its reviewed mapping."""
    pack = load_reference_pack() if pack is None else pack
    validate_reference_pack(pack)
    evolution_rows = []
    for row in pack.get("species", []):
        reference = row.get("evolution_reference")
        evolution_rows.append({"key": row["key"], "name": row["name"],
                               "national_dex": row["national_dex"], "types": row["type_names"],
                               "evolution": ({"method": reference.get("method", "EVO_LEVEL"),
                                              "level": reference.get("level"),
                                              "target_symbol": reference["target_symbol"],
                                              "item": reference.get("item"),
                                              "conditions": reference.get("conditions", []),
                                              "native_method": UE55_EVOLUTION_METHODS.get(
                                                  reference.get("method", "EVO_LEVEL")),
                                              "writable": (reference.get("method", "EVO_LEVEL") == "EVO_LEVEL"
                                                           and not reference.get("conditions")
                                                           and "item" not in reference)}
                                             if reference else None)})
    moves = [{"key": row["key"], "name": row["name"], "source_enum_id": row.get("source_enum_id"),
              "power": row["fields"]["power"], "accuracy": row["fields"]["accuracy"],
              "pp": row["fields"]["pp"], "type": row["type_name"], "category": row["category_name"],
              "reference_effect": row["reference_effect"], "effect_description": row.get("effect_description"),
              "supported": row["effect_mapping"]["supported"]} for row in pack.get("moves", [])]
    abilities = [{"key": row["key"], "name": row["name"], "source_enum_id": row.get("source_enum_id"),
                  "rule": row["rule"], "native_effect": row.get("native_effect"),
                  "needs_native": row["needs_native"]} for row in pack.get("abilities", [])]
    items = [{"key": row["key"], "name": row["name"], "source_enum_id": row.get("source_enum_id"),
              "price": row["price"], "use": row["use"],
              "acquisition": row["acquisition"], "needs_native": row["needs_native"]}
             for row in pack.get("items", [])]
    tables = {"species": evolution_rows, "moves": moves, "abilities": abilities, "items": items}
    return {"format": "gba-reference-catalog-1", "generation": 9, "source": copy.deepcopy(pack["source"]),
            "counts": {name: len(rows) for name, rows in tables.items()},
            "new_ids": {"species": 1200, "moves": 938, "abilities": 342, "items": 800},
            "limit": "One verified new ID per table; reference entries without a native mapping stay read-only.",
            "tables": tables}


def reference_blueprint(project, selection, pack=None, *, wild_carriers=None,
                        allow_item_placeholder=False, evolution_target=None):
    """Translate reviewed reference entries into a plain content blueprint.

    The result has exactly the sections content_config accepts, so it can be
    saved and reused with `content-plan`, `content-apply` and `content-verify`.
    """
    pack = load_reference_pack() if pack is None else pack
    validate_reference_pack(pack)
    if not isinstance(selection, dict):
        raise RomError("Reference selection must be a section->key object")
    unknown = set(selection) - set(SECTION_TO_TABLE)
    if unknown:
        raise RomError(f"Unknown reference selection sections: {', '.join(sorted(unknown))}")
    blueprint = {"format": BLUEPRINT_FORMAT}
    for section, key in selection.items():
        table = SECTION_TO_TABLE[section]
        if not isinstance(key, str):
            raise RomError(f"Reference selection {section} must name a reference key")
        plan = prepare_reference(project.adapter, table, key, pack,
                                 evolution_target=evolution_target if table == "species" else None)
        if plan["needs_native"] and not table == "items":
            raise RomError(f"Reference {table}/{key} has no reviewed native mapping; it cannot enter a blueprint")
        if table == "items":
            if not allow_item_placeholder:
                raise RomError("Item reference needs explicit allow_item_placeholder; its native hold effect is not implemented")
            blueprint["item"] = {"template": VERIFIED_ITEM_TEMPLATE, **plan["placeholder"]["fields"],
                                 "acquisition": {"wild_carriers": copy.deepcopy(wild_carriers or [])}}
        elif table == "moves":
            blueprint["move"] = {"template": plan["template_id"], **copy.deepcopy(plan["fields"])}
        elif table == "abilities":
            blueprint["ability"] = copy.deepcopy(plan["fields"])
        else:
            blueprint["species"] = {**copy.deepcopy(plan["fields"]),
                                    "evolutions": copy.deepcopy(plan["evolution"]["rows"]),
                                    "level_up": [], "tm": [False] * 128, "tutor": [False] * 127}
    return blueprint
