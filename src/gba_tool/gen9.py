"""Ninth-generation content: catalogue, capacity planning and verified import.

The pack (``data/gen9.json``) is a read-only fact base covering Pokémon Scarlet
and Violet, both halves of The Hidden Treasure of Area Zero and the additions
that shipped with Pokémon Champions. It never claims that a mechanic exists in
this engine:

  * A species row can be written only when the pinned header states every engine
    field the tool needs (six base stats, catch rate, exp yield, gender, egg
    cycles, friendship, growth rate, egg groups) and its types exist in UE55.
  * Selected moves have native mechanics mapped and tested individually;
    full battle interactions and dedicated animations remain unverified.
    Other move rows carry numbers only and retain the plain-damage template.
    Upstream ``EFFECT_`` constants are never written into this engine.
  * A newly allocated ability beyond ``earth_eater`` has no new battle effect
    installed; its other native interactions are not exhaustively verified.
    Existing ROM abilities keep their own effects;
    for example, the native Sharpness ability is already present at ID 79.
  * An item can only be imported as a placeholder on template 181, with its
    unrelated Macho Brace held effect cleared.
  * Forms, Mega Evolution and the Stellar type have no engine representation at
    all; they are catalogued with the reason they cannot be written.

Capacity is planned before anything is written: the caller is told exactly how
many slots each category has left, and the whole selection is refused if it does
not fit. Nothing is imported partially.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from .adapters import encode_text
from .capacity import MAX_NEW_IDS, SOURCE_COUNTS, apply as grow_capacity, current_counts
from .reference_data import UE55_EVOLUTION_METHODS, UE55_TYPES
from .rom import RomError

PACK_FORMAT = "gba-reference-pack-2"
PACK_PATH = Path(__file__).with_name("data") / "gen9.json"
FIRST_IDS = {"species": 1200, "moves": 938, "abilities": 342, "items": 800}
# Field widths verified in the native tables; a name that does not fit is a hard
# refusal, never a silent truncation.
NAME_BYTES = {"species": 11, "moves": 13, "abilities": 13, "items": 14}
SECTIONS = ("abilities", "moves", "items", "species")
# Ability IDs 1..72 keep the official order; ID 73 is already different.
GEN3_ABILITY_CEILING = 72
KIND_ALIASES = {"species": "species", "pokemon": "species", "moves": "moves", "move": "moves",
                "abilities": "abilities", "ability": "abilities", "items": "items", "item": "items"}


def load_pack(path=None):
    path = PACK_PATH if path is None else Path(path)
    if path.stat().st_size > 2 * 1024 * 1024:
        raise RomError("Ninth-generation pack exceeds 2 MiB")
    try:
        pack = json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise RomError(f"Invalid ninth-generation pack JSON: {error}") from error
    validate_pack(pack)
    return pack


def validate_pack(pack):
    if not isinstance(pack, dict) or pack.get("format") != PACK_FORMAT or pack.get("generation") != 9:
        raise RomError("Unsupported ninth-generation pack format")
    source = pack.get("source")
    if (not isinstance(source, dict) or not isinstance(source.get("commit"), str)
            or len(source["commit"]) != 40):
        raise RomError("Ninth-generation pack requires a pinned source commit")
    for kind in ("species", "moves", "abilities", "items"):
        rows = pack.get(kind)
        if not isinstance(rows, list) or len(rows) > 2048:
            raise RomError(f"Pack section {kind} must be a bounded list")
        seen = set()
        for row in rows:
            key = row.get("key")
            if not isinstance(key, str) or not key or key in seen:
                raise RomError(f"Pack {kind} entries require unique keys")
            seen.add(key)
            if row.get("status") not in ("writable", "catalog", "inert", "placeholder"):
                raise RomError(f"Pack {kind}/{key} has an unknown status")
            if not isinstance(row.get("name"), str) or not row["name"].strip():
                raise RomError(f"Pack {kind}/{key} requires a display name")
    for kind, limit in (("species", 1025), ("moves", 1200), ("abilities", 400), ("items", 3000)):
        for row in pack[kind]:
            reference = row.get("source_enum_id", row.get("national_dex"))
            if reference is not None and (type(reference) is not int or not 1 <= reference <= limit):
                raise RomError(f"Pack {kind}/{row['key']} has an out-of-range source number")
    return []


def summary(pack=None):
    pack = load_pack() if pack is None else pack
    validate_pack(pack)
    counts = {kind: len(pack.get(kind, [])) for kind in ("species", "moves", "abilities", "items")}
    status = {kind: {state: sum(1 for row in pack.get(kind, []) if row["status"] == state)
                     for state in sorted({row["status"] for row in pack.get(kind, [])})}
              for kind in counts}
    works = {}
    for kind in counts:
        for row in pack.get(kind, []):
            works[row.get("work", "related")] = works.get(row.get("work", "related"), 0) + 1
    return {"format": PACK_FORMAT, "source": copy.deepcopy(pack["source"]),
            "counts": counts, "status": status, "works": works,
            "forms": len(pack.get("forms", [])), "mega": len(pack.get("mega", [])),
            "changes": len(pack.get("changes", [])),
            "notes": copy.deepcopy(pack.get("notes", [])),
            "engine_limits": {
                "species_slots": MAX_NEW_IDS["species"],
                "move_slots": MAX_NEW_IDS["moves"],
                "move_effects": "部分招式已复用原生机制并执行定向验证；完整战斗尚未验证，其他招式仅导入数值",
                "ability_slots": MAX_NEW_IDS["abilities"],
                "item_slots": MAX_NEW_IDS["items"],
                "forms": "本引擎没有形态表；forms/mega 只能作为资料登记",
                "pokedex_text": "图鉴文本表只有 906 条，朱紫图鉴号 906..1025 越界",
                "stellar_type": "UE55 没有星晶属性编号",
            }}


def _kind(name):
    if name not in KIND_ALIASES:
        raise RomError(f"Unknown content section {name}")
    return KIND_ALIASES[name]


def _entries(pack, kind, query):
    if kind == "species":
        if type(query) is int:
            return [row for row in pack["species"] if row.get("national_dex") == query]
        return [row for row in pack["species"] if row["key"] == query]
    return [row for row in pack[kind] if row["key"] == query]


def describe(pack=None, kind="species", key=None):
    pack = load_pack() if pack is None else pack
    kind = _kind(kind)
    rows = _entries(pack, kind, key)
    if len(rows) != 1:
        raise RomError(f"Pack {kind}/{key} is absent or ambiguous")
    row = copy.deepcopy(rows[0])
    if kind == "species":
        row["forms"] = [form for form in pack.get("forms", [])
                        if str(form.get("national_dex_no")) == str(row.get("national_dex"))]
        row["mega"] = [mega for mega in pack.get("mega", [])
                       if str(mega.get("national_dex_no")) == str(row.get("national_dex"))]
    return row


def search(pack=None, query=None, kind=None, work=None, limit=50):
    """Read-only lookup over names, dex numbers, types and work codes."""
    pack = load_pack() if pack is None else pack
    kinds = [_kind(kind)] if kind else ["species", "moves", "abilities", "items"]
    text = str(query or "").strip().lower()
    results = []
    for name in kinds:
        for row in pack.get(name, []):
            if work and row.get("work") != work:
                continue
            haystack = " ".join(str(row.get(field, "")) for field in
                                ("key", "name", "english_name", "national_dex", "type_name",
                                 "type_names", "source_symbol", "reference_effect"))
            if text and text not in haystack.lower():
                continue
            results.append({"kind": name, "key": row["key"], "name": row["name"],
                            "national_dex": row.get("national_dex"),
                            "work": row.get("work"), "status": row.get("status")})
    return {"query": query, "count": len(results), "limit": limit, "results": results[:limit]}


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

def _normalize_selection(selection):
    if not isinstance(selection, dict) or not selection:
        raise RomError("Selection must name at least one section")
    normalized = {kind: [] for kind in SECTIONS}
    for name, values in selection.items():
        if name == "ability_aliases":
            if not isinstance(values, dict) or any(not isinstance(key, str) or
                                                   not isinstance(value, (str, int))
                                                   for key, value in values.items()):
                raise RomError("ability_aliases must map slugs to a ROM ability name or ID")
            continue
        kind = _kind(name)
        if not isinstance(values, (list, tuple)) or not values:
            raise RomError(f"Selection {name} must be a non-empty list")
        for value in values:
            if isinstance(value, str) or type(value) is int:
                normalized[kind].append(value)
            elif isinstance(value, dict) and "key" in value:
                normalized[kind].append(value)
            else:
                raise RomError(f"Selection {name} accepts keys, dex numbers or {{key, name}} objects")
    return normalized


def _ability_catalog(adapter):
    catalog = {}
    for entry in adapter.records("abilities"):
        catalog.setdefault(entry["name"], entry["id"])
    return catalog


def _ability_index(pack, catalog, pending, slugs, overrides=None):
    """Resolve pack ability slugs to ROM IDs.

    Three sources, in order: a ninth-generation ability in the pack (possibly
    created earlier in the same batch), an alias pair verified against this ROM,
    or an explicit name supplied by the caller. Anything else stays unresolved -
    the legacy Chinese names are not derivable from the pinned sources.
    """
    overrides = overrides or {}
    by_slug = {row["key"]: row for row in pack["abilities"]}
    aliases = pack.get("ability_aliases", {})
    official = pack.get("ability_official_ids", {})
    by_id = {value: name for name, value in catalog.items()}
    mapping = {}
    for slug in dict.fromkeys(slugs):
        row = by_slug.get(slug)
        override = overrides.get(slug)
        if override:
            if type(override) is int and override in by_id:
                mapping[slug] = ("explicit", override, by_id[override])
            elif isinstance(override, str) and override in catalog:
                mapping[slug] = ("explicit", catalog[override], override)
            else:
                mapping[slug] = ("invalid", None, str(override))
        elif row is not None:
            if row["name"] in catalog:
                mapping[slug] = ("existing", catalog[row["name"]], row["name"])
            elif slug in pending:
                mapping[slug] = ("pending", pending[slug], row["name"])
            else:
                mapping[slug] = ("missing", None, row["name"])
        elif slug in aliases and aliases[slug] in catalog:
            mapping[slug] = ("alias", catalog[aliases[slug]], aliases[slug])
        elif (official.get(slug) or GEN3_ABILITY_CEILING + 1) <= GEN3_ABILITY_CEILING \
                and official.get(slug) in by_id:
            # Beyond ID 72 this engine uses its own numbering.
            mapping[slug] = ("gen3", official[slug], by_id[official[slug]])
        else:
            mapping[slug] = ("missing", None, slug)
    return mapping


def _name_bytes(text):
    try:
        return len(encode_text(text))
    except RomError:
        return None


def _description_text(text):
    """Use the game's supported paired quotation marks for source ASCII quotes."""
    parts = text.split('"')
    return "".join(part + ("“" if index % 2 == 0 else "”")
                   for index, part in enumerate(parts[:-1])) + parts[-1]


def unresolved_abilities(pack, adapter):
    """Slugs used by the species table that this ROM cannot resolve yet."""
    aliases = pack.get("ability_aliases", {})
    official = pack.get("ability_official_ids", {})
    catalog = _ability_catalog(adapter)
    by_id = set(catalog.values())
    in_pack = {row["key"] for row in pack["abilities"]}
    slugs = sorted({slug for row in pack["species"] for slug in row.get("ability_slugs", [])})
    missing = []
    for slug in slugs:
        if slug in in_pack:
            continue
        if slug in aliases and aliases[slug] in catalog:
            continue
        value = official.get(slug)
        if value is not None and value <= GEN3_ABILITY_CEILING and value in by_id:
            continue
        missing.append(slug)
    return missing


def alias_template(project, path, pack=None):
    """Write a fill-in-the-blank alias file for legacy abilities.

    The pinned sources never state the Chinese name of a pre-generation-nine
    ability, so the only safe route is an explicit one-time mapping that the
    tool then verifies against this ROM's own ability table.
    """
    import json as _json
    pack = load_pack() if pack is None else pack
    missing = unresolved_abilities(pack, project.adapter)
    catalog = [{"id": entry["id"], "name": entry["name"]}
               for entry in project.adapter.records("abilities")]
    payload = {"format": "gba-gen9-ability-aliases-1",
               "note": "把每个英文特性 slug 填成本 ROM 的特性中文名（或编号）。"
                       "工具会校验名称必须存在于当前 ROM；留空表示仍然不导入依赖该特性的物种。",
               "aliases": {slug: "" for slug in missing},
               "unresolved": missing,
               "rom_abilities": catalog}
    Path(path).write_text(_json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(path), "unresolved": len(missing), "rom_abilities": len(catalog)}


def load_aliases(path):
    import json as _json
    payload = _json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or payload.get("format") != "gba-gen9-ability-aliases-1":
        raise RomError("Alias file must be a gba-gen9-ability-aliases-1 document")
    aliases = payload.get("aliases")
    if not isinstance(aliases, dict):
        raise RomError("Alias file requires an aliases object")
    return {key: value for key, value in aliases.items()
            if isinstance(key, str) and isinstance(value, (str, int)) and value not in ("", None)}


def plan(project, selection, pack=None, aliases=None):
    """Read-only plan: what would be written, what cannot be, and why."""
    pack = load_pack() if pack is None else pack
    validate_pack(pack)
    if aliases:
        selection = {**selection,
                     "ability_aliases": {**(selection.get("ability_aliases") or {}), **aliases}}
    wanted = _normalize_selection(selection)
    adapter = project.adapter
    state = current_counts(project.rom)
    remaining = {kind: MAX_NEW_IDS[kind] - state[kind] for kind in SECTIONS}
    # One pass per table: name -> id, so planning 120 rows stays linear.
    existing_by_name = {kind: {record["name"]: record["id"] for record in adapter.records(kind)}
                        for kind in SECTIONS}

    # Only accepted abilities receive IDs; species planning follows their decisions.
    pending_abilities = {}
    pending_ability_names = {}
    conflicting_abilities = set()
    catalog = _ability_catalog(adapter)
    batch_aliases = selection.get("ability_aliases") or {}

    entries = []
    species_rows = []
    needed = {kind: 0 for kind in SECTIONS}
    for kind in SECTIONS:
        seen = set()
        planned_names = {}
        for item in wanted[kind]:
            key = item["key"] if isinstance(item, dict) else item
            display = item.get("name") if isinstance(item, dict) else None
            matches = _entries(pack, kind, key)
            if len(matches) != 1:
                raise RomError(f"Pack {kind}/{key} is absent or ambiguous")
            row = matches[0]
            if row["key"] in seen:
                raise RomError(f"Duplicate selection {kind}/{row['key']}; select each entry once")
            seen.add(row["key"])
            record = {"kind": kind, "key": row["key"], "name": display or row["name"],
                      "status": row["status"], "action": "skip", "reason": "", "fields": {}}
            if record["name"] in planned_names:
                record.update(action="refuse", status="name_collision",
                              reason=f"本批次与 {kind}/{planned_names[record['name']]} 同名："
                                     f"{record['name']}；不同条目需要不同名称，请显式改名")
                if kind == "abilities":
                    conflicting_abilities.add(row["key"])
                entries.append(record)
                continue
            existing = existing_by_name[kind].get(record["name"])
            if existing is not None:
                record.update(action="exists", reason=f"当前 ROM 已有同名条目 {existing}",
                              target_id=existing)
                if kind == "moves":
                    from .native_gen9_moves import fields_for, specification, verify as verify_native_move
                    mapping = specification(row)
                    if mapping:
                        try:
                            verified = verify_native_move(project, existing, mapping["effect_mapping"])["ok"]
                        except RomError:
                            verified = False
                        if verified:
                            record.update(mapping)
                            record["fields"] = {**fields_for(mapping["effect_mapping"]), "name": record["name"]}
                        else:
                            record.update(effect_status="existing_mechanism_unverified",
                                          native_effects=[], native_execution_verified=False,
                                          full_battle_verified=False,
                                          effect_limitations=["同名条目没有通过机制字节核验，未将名称视为机制实现"])
                            record["reason"] += "；其原生机制未通过核验，保留现有数据"
                if (kind == "abilities" and row["key"] == "sharpness"
                        and row.get("source_symbol") == "ABILITY_SHARPNESS"
                        and record["name"] == row["name"] == "锋锐" and existing == 79):
                    from .rom_profiles import VERIFIED_SHA256
                    if project.rom.sha256 == VERIFIED_SHA256:
                        record.update(status="existing_native", inert=False,
                                      native_execution_verified=True,
                                      reason="复用原 ROM 的锋锐特性 79；切割招式加成已通过原生函数验证")
                if kind == "abilities":
                    pending_abilities[row["key"]] = existing
                    pending_ability_names[row["key"]] = record["name"]
                planned_names[record["name"]] = row["key"]
                entries.append(record)
                continue
            width = _name_bytes(record["name"])
            if width is None:
                record.update(action="refuse", status="name",
                              reason="名称含有本 ROM 字符表无法编码的字符，请用 {\"key\", \"name\"} 换一个可编码的名称")
                entries.append(record)
                continue
            if width > NAME_BYTES[kind]:
                record.update(action="refuse", status="name",
                              reason=f"名称编码后 {width} 字节，超过本表 {NAME_BYTES[kind]} 字节上限")
                entries.append(record)
                continue
            if row["status"] == "catalog":
                record.update(action="refuse",
                              reason="固定来源缺少引擎字段：" + "、".join(row.get("missing_fields") or ["未说明"]))
                entries.append(record)
                continue
            if kind == "species":
                types = row["type_names"]
                if any(name not in UE55_TYPES for name in types):
                    record.update(action="refuse", reason="属性在本 ROM 无对应编号（星晶属性未实现）")
                    entries.append(record)
                    continue
                overrides = {**batch_aliases, **((item.get("abilities") or {})
                                                 if isinstance(item, dict) else {})}
                slugs = row.get("ability_slugs", [])
                ability_map = _ability_index(pack, catalog, pending_abilities, slugs, overrides)
                for slug in slugs:
                    if slug in conflicting_abilities and not overrides.get(slug):
                        ability_map[slug] = ("missing", None, slug)
                    elif slug in pending_abilities and not overrides.get(slug):
                        ability_map[slug] = ("pending", pending_abilities[slug],
                                             pending_ability_names[slug])
                unresolved = [slug for slug in slugs
                              if ability_map[slug][0] in ("missing", "invalid")]
                if unresolved:
                    in_pack = {row["key"] for row in pack["abilities"]}
                    pending = [slug for slug in unresolved if slug in in_pack]
                    legacy = [slug for slug in unresolved if slug not in in_pack]
                    parts = []
                    if pending:
                        parts.append("第九世代特性尚未在本 ROM 建立：" + "、".join(pending) +
                                     "（请在本次选择的 abilities 中一并导入）")
                    if legacy:
                        parts.append("旧世代特性无法解析：" + "、".join(legacy) +
                                     "（请用 ability_aliases 给出本 ROM 的中文特性名）")
                    record.update(action="refuse", reason="；".join(parts))
                    entries.append(record)
                    continue
                record["fields"] = _species_fields(row, ability_map)
                species_rows.append((record, row))
            elif kind == "moves":
                record["fields"] = _move_fields(row)
                from .native_gen9_moves import fields_for, specification
                from .native_torque import MAPPINGS as torque_mappings
                mapping = specification(row)
                # shortcut: these mappings are upgraded only after fixed IDs exist; generalize the template validator before fresh imports.
                if row["key"] == "ruination" or row["key"] in torque_mappings:
                    mapping = None
                if mapping:
                    record.update(mapping)
                    record["fields"].update(fields_for(mapping["effect_mapping"]))
                else:
                    record.update(effect_template=1, effect_status="numeric_only",
                                  native_effects=[], native_execution_verified=False,
                                  full_battle_verified=False,
                                  effect_limitations=["仅导入数值，原生特殊机制尚未实现"])
            elif kind == "abilities":
                next_id = FIRST_IDS["abilities"] + state["abilities"] + needed["abilities"]
                if (next_id == FIRST_IDS["abilities"]) != (row["key"] == "earth_eater"):
                    record.update(action="refuse", status="native_slot",
                                  reason="原生土食效果固定在新增特性编号 342；请先以土食占用该位置，"
                                         "且不要把土食分配到其他编号")
                    entries.append(record)
                    continue
                record["fields"] = {"name": record["name"], "description": row.get("rule") or ""}
                record["inert"] = row["status"] == "inert"
            else:
                record["fields"] = {"name": record["name"], "description": "效果待实现",
                                    "price": min(int(row.get("price") or 0), 65535), "hold_param": 0,
                                    "hold_effect": 0}
                record["placeholder_template"] = 181
            if kind in ("abilities", "items"):
                try:
                    if len(encode_text(record["fields"]["description"])) > 4096:
                        raise RomError("说明超过 4096 字节")
                except RomError as error:
                    record.update(action="refuse", status="description", reason=f"说明无法写入：{error}")
                    entries.append(record)
                    continue
            if record["action"] != "refuse":
                record["fields"]["name"] = record["name"]
                record["action"] = "add"
                record["target_id"] = FIRST_IDS[kind] + state[kind] + needed[kind]
                needed[kind] += 1
                planned_names[record["name"]] = row["key"]
                if kind == "abilities":
                    pending_abilities[row["key"]] = record["target_id"]
                    pending_ability_names[row["key"]] = record["name"]
            entries.append(record)

    species_targets = {entry["key"]: entry["target_id"] for entry in entries
                       if entry["kind"] == "species" and entry["action"] in ("add", "exists")}
    for record, row in species_rows:
        record["evolution"] = _evolution_plan(row, species_targets)

    capacity_ok = all(needed[kind] <= remaining[kind] for kind in SECTIONS)
    overflow = {kind: {"needed": needed[kind], "remaining": remaining[kind],
                       "ceiling": MAX_NEW_IDS[kind]} for kind in SECTIONS
                if needed[kind] > remaining[kind]}
    return {"format": "gba-gen9-plan-1", "source": copy.deepcopy(pack["source"]),
            "entries": entries,
            "counts": {"needed": needed, "remaining": remaining, "current": state},
            "capacity_ok": capacity_ok, "overflow": overflow,
            "ok": capacity_ok and all(entry["action"] != "refuse" for entry in entries),
            "emulator_verified": False}


def _species_fields(row, ability_map):
    fields = copy.deepcopy(row["fields"])
    types = [UE55_TYPES[name] for name in row["type_names"]]
    fields["types"] = [types[0], types[0]] if len(types) == 1 else types[:2]
    ability_ids = [ability_map[slug][1] for slug in row.get("ability_slugs", [])]
    if not ability_ids:
        raise RomError("A species requires at least one resolvable ability")
    # Native layout: slot 1 and slot 2 are the normal abilities, slot 3 is the
    # hidden one. A species with two abilities repeats the first in slot 2.
    if len(ability_ids) == 1:
        ability_ids = [ability_ids[0]] * 3
    elif len(ability_ids) == 2:
        ability_ids = [ability_ids[0], ability_ids[0], ability_ids[1]]
    fields["abilities"] = ability_ids[:3]
    fields["name"] = row["name"]
    return fields


def _move_fields(row):
    fields = copy.deepcopy(row["fields"])
    fields["type"] = UE55_TYPES[row["type_name"]]
    fields["category"] = {"PHYSICAL": 0, "SPECIAL": 1, "STATUS": 2}[row["category_name"]]
    fields["name"] = row["name"]
    return fields


def _evolution_plan(row, species_targets):
    evolution = row.get("evolution_reference")
    if not evolution:
        return {"status": "none", "rows": [], "reason": "固定来源未登记进化关系"}
    method = evolution.get("method", "EVO_LEVEL")
    if method not in UE55_EVOLUTION_METHODS or evolution.get("conditions") or "item" in evolution:
        return {"status": "deferred", "rows": [],
                "reason": f"{method} 在本 ROM 未核实原生触发行，只记录不写入"}
    target_key = evolution.get("target_key")
    if not target_key or target_key not in species_targets:
        return {"status": "deferred", "rows": [],
                "reason": "进化目标未在本批次通过预检，本引擎无法凭空创建该编号"}
    return {"status": "resolved", "rows": [{"method": 4, "qualifier": 0,
                                            "parameter": evolution.get("level"),
                                            "target": species_targets[target_key],
                                            "auxiliary": 0}],
            "reason": "目标在本批次通过预检，使用其实际新增或已有编号"}


# ---------------------------------------------------------------------------
# Apply and verify
# ---------------------------------------------------------------------------

def apply(project, selection, pack=None, aliases=None, skip_refused=False):
    """Grow capacity and write every planned record in one atomic transaction.

    By default a single refused entry aborts the whole batch. With
    ``skip_refused`` the refused rows are left out of the write but are still
    reported, so a bulk import can proceed while nothing is silently dropped.
    """
    report = plan(project, selection, pack, aliases=aliases)
    if not report["capacity_ok"]:
        detail = "；".join(f"{kind} 需要 {value['needed']} 个，只剩 {value['remaining']} 个（上限 {value['ceiling']}）"
                          for kind, value in report["overflow"].items())
        raise RomError("内容超出已验证容量，未写入任何字节：" + detail)
    refused = [entry for entry in report["entries"] if entry["action"] == "refuse"]
    if refused and not skip_refused:
        raise RomError("以下条目无法写入，未写入任何字节：" +
                       "；".join(f"{entry['kind']}/{entry['key']}：{entry['reason']}" for entry in refused[:4]))
    report["refused"] = [{"kind": entry["kind"], "key": entry["key"], "reason": entry["reason"]}
                         for entry in refused]
    additions = [entry for entry in report["entries"] if entry["action"] == "add"]
    if not additions:
        raise RomError("没有需要新增的条目：选中的内容已存在于当前 ROM")

    needed = {kind: report["counts"]["needed"][kind] for kind in SECTIONS}
    current = report["counts"]["current"]
    targets = {kind: max(current[kind], current[kind] + needed[kind]) for kind in SECTIONS}
    adapter = project.adapter
    with project.rom.transaction("Import ninth-generation content"):
        if any(targets[kind] != current[kind] for kind in SECTIONS):
            grow_capacity(project, targets)
        for entry in additions:
            if entry["kind"] == "species":
                adapter.update_record("species", entry["target_id"], entry["fields"])
                adapter.update_record("evolutions", entry["target_id"],
                                      {"evolutions": entry["evolution"]["rows"]})
                adapter.update_record("level_up", entry["target_id"], {"moves": []})
                adapter.update_record("tm", entry["target_id"], {"compatible": [False] * 128})
                adapter.update_record("tutor", entry["target_id"], {"compatible": [False] * 127})
            elif entry["kind"] == "moves":
                if entry.get("effect_mapping"):
                    from .native_gen9_moves import install
                    install(project, entry["target_id"], entry["fields"], entry["effect_mapping"])
                else:
                    adapter.update_record("moves", entry["target_id"], entry["fields"])
            elif entry["kind"] == "abilities":
                adapter.update_record("abilities", entry["target_id"], entry["fields"])
            else:
                adapter.update_record("items", entry["target_id"], entry["fields"])
        errors = [issue for issue in project.validate() if issue["severity"] == "error"]
        if errors:
            raise RomError("导入后项目校验失败：" + "; ".join(issue["message"] for issue in errors[:3]))
    report["applied"] = True
    report["targets"] = targets
    report["total_counts"] = {kind: SOURCE_COUNTS[kind] + current_counts(project.rom)[kind]
                              for kind in SECTIONS}
    return report


def verify(project, report):
    """Re-read every written record and compare it with the plan."""
    adapter = project.adapter
    checks = []

    def check(label, ok, detail=""):
        checks.append({"check": label, "status": "pass" if ok else "fail", "detail": detail})

    for entry in report.get("entries", []):
        if entry.get("action") not in ("add", "exists"):
            continue
        kind, target = entry["kind"], entry.get("target_id")
        if target is None:
            continue
        record = adapter.get_record(kind, target)
        check(f"{kind}/{entry['key']} name", record.get("name") == entry["name"],
              f"id {target}")
        if entry["action"] == "add":
            for field, expected in entry.get("fields", {}).items():
                actual = record.get(field)
                check(f"{kind}/{entry['key']} {field}", actual == expected)
        if entry.get("fields", {}).get("stats"):
            check(f"{kind}/{entry['key']} stats", record.get("stats") == entry["fields"]["stats"])
        if entry.get("fields", {}).get("types"):
            check(f"{kind}/{entry['key']} types", record.get("types") == entry["fields"]["types"])
        if kind == "species" and entry.get("evolution"):
            rows = [row for row in adapter.get_record("evolutions", target)["evolutions"]
                    if row.get("method") or row.get("target")]
            expected = entry["evolution"]["rows"]
            check(f"{kind}/{entry['key']} evolutions", rows == expected,
                  f"expected {len(expected)} rows")
        if kind == "moves" and entry.get("fields", {}).get("power") is not None:
            check(f"{kind}/{entry['key']} numbers", record.get("power") == entry["fields"]["power"])
            if entry.get("effect_mapping"):
                from .native_gen9_moves import verify as verify_native_move
                result = verify_native_move(project, target, entry["effect_mapping"])
                check(f"{kind}/{entry['key']} native mechanisms", result["ok"],
                      "pinned native row and trait list, borrowed animation; complete battle unverified")
    failed = [row for row in checks if row["status"] == "fail"]
    return {"status": "pass" if not failed else "fail", "checks": checks,
            "summary": {"total": len(checks), "passed": len(checks) - len(failed),
                        "failed": len(failed)},
            "emulator_verified": False}
