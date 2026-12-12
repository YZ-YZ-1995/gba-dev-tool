"""Build the ninth-generation reference pack from pinned, local sources.

Inputs (all read-only, hashed into the output provenance):

  * references/scarlet-violet/*.h        engine-facing facts from the pinned
    pokeemerald-expansion commit: base stats, types, abilities, catch rate,
    exp yield, gender, egg groups, growth rate, move numbers, item prices.
  * references/ue56-upstream/...        the same commit's Gen 1/2/5/8 families,
    which define Gen 9 evolutions of species introduced in earlier generations.
  * references/sv-champions/data/*.csv   Chinese names, work attribution, forms,
    Mega records and version changes, built by build_sv_champions_dataset.py.

Output: src/gba_tool/data/gen9.json  (format gba-reference-pack-2)

Rules enforced here, not in the consumer: nothing is filled in by guesswork. A
field that the sources do not state stays absent and is listed in
`missing_fields`; the entry then carries status "catalog" and cannot be written
into the ROM. Type IDs, egg-group numbers and growth rates are translated from
the upstream enums into the UE55 numbering that the tool actually verified.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
SV = REF / "scarlet-violet"
UPSTREAM = REF / "ue56-upstream"
DATASET = REF / "sv-champions" / "data"
OUT = ROOT / "src" / "gba_tool" / "data" / "gen9.json"

COMMIT = "201cbf9668b92cf66eabff8ba31aeef5314f6a1a"
REPOSITORY = "https://github.com/rh-hideout/pokeemerald-expansion"

# Upstream enum -> UE55 field. Only symbols that exist in both are mapped; an
# unmapped type (TYPE_STELLAR) makes the entry catalog-only instead of silently
# becoming a wrong type.
TYPES = {"NORMAL": "NORMAL", "FIGHTING": "FIGHTING", "FLYING": "FLYING", "POISON": "POISON",
         "GROUND": "GROUND", "ROCK": "ROCK", "BUG": "BUG", "GHOST": "GHOST", "STEEL": "STEEL",
         "FIRE": "FIRE", "WATER": "WATER", "GRASS": "GRASS", "ELECTRIC": "ELECTRIC",
         "PSYCHIC": "PSYCHIC", "ICE": "ICE", "DRAGON": "DRAGON", "DARK": "DARK", "FAIRY": "FAIRY"}
# The upstream egg-group enum starts at MONSTER=0; this engine stores the Gen 3
# numbering, which starts at 1. Verified against the 21 curated entries.
EGG_GROUPS = {"MONSTER": 1, "WATER_1": 2, "BUG": 3, "FLYING": 4, "FIELD": 5, "FAIRY": 6,
              "GRASS": 7, "HUMAN_LIKE": 8, "WATER_3": 9, "MINERAL": 10, "AMORPHOUS": 11,
              "WATER_2": 12, "DITTO": 13, "DRAGON": 14, "NO_EGGS_DISCOVERED": 15}
GROWTH = {"MEDIUM_FAST": 0, "ERRATIC": 1, "FLUCTUATING": 2, "MEDIUM_SLOW": 3, "FAST": 4, "SLOW": 5}
CATEGORY = {"DAMAGE_CATEGORY_PHYSICAL": "PHYSICAL", "DAMAGE_CATEGORY_SPECIAL": "SPECIAL",
            "DAMAGE_CATEGORY_STATUS": "STATUS"}
EV_BITS = {"HP": 0, "ATTACK": 2, "DEFENSE": 4, "SPEED": 6, "SPATTACK": 8, "SPDEFENSE": 10}
WORKS = {"宝可梦 朱/紫（本体）": "base", "零之秘宝·前篇 碧之假面": "dlc1",
         "零之秘宝·后篇 蓝之圆盘": "dlc2"}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strip_strings(text):
    """Remove string literals so comment/quote contents never look like fields."""
    return re.sub(r'"(?:[^"\\]|\\.)*"', '""', text)


def parse_entries(text, pattern):
    """Split a generated table into (constant, block) pairs."""
    marks = list(re.finditer(pattern, text))
    out = {}
    for index, match in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        block = text[match.end():end]
        if block.lstrip().startswith("{"):
            # Stop at this initializer, before following macro definitions or declarations.
            masked = re.sub(r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/',
                            lambda token: " " * len(token.group()), block, flags=re.S)
            depth = 0
            for offset, char in enumerate(masked):
                depth += (char == "{") - (char == "}")
                if char == "}" and depth == 0:
                    block = block[:offset + 1]
                    break
        out[match.group(1)] = block
    return out


def one(pattern, block, cast=int):
    match = re.search(pattern, block)
    return cast(match.group(1)) if match else None


def percent_female(text):
    """Reproduce PERCENT_FEMALE(): 100 -> 254, 0 -> 0, else percent*255/100."""
    if text is None:
        return None
    if text == "MON_GENDERLESS":
        return 255
    if text == "MON_FEMALE":
        return 254
    if text == "MON_MALE":
        return 0
    match = re.fullmatch(r"PERCENT_FEMALE\(([\d.]+)\)", text.strip())
    if not match:
        return None
    value = float(match.group(1))
    if value == 100:
        return 254
    if value == 0:
        return 0
    return int(value * 255 / 100)


def friendship_value(text):
    if text is None:
        return None
    text = text.strip()
    if text.isdigit():
        return int(text)
    if text == "STANDARD_FRIENDSHIP":  # P_UPDATED_FRIENDSHIP >= GEN_8 -> 50
        return 50
    match = re.fullmatch(r"FRIENDSHIP_(\d+)", text)
    return int(match.group(1)) if match else None


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

def parse_species(text):
    entries = parse_entries(text, r"\[(SPECIES_[A-Z0-9_]+)\]\s*=\s*")
    # Ogerpon's eight forms are produced by a macro; its shared body lives in the
    # macro definition and the per-form type/ability come from the call site.
    logical_lines = re.sub(r"\\\r?\n", "", text)
    macro = re.search(r"#define OGERPON_SPECIES_INFO\(([^)]*)\)([^\n]*)", logical_lines)
    macro_body = macro.group(2) if macro else ""
    parsed = {}
    for name, block in entries.items():
        body = block if block.lstrip().startswith("{") else ""
        call = re.match(r"\s*OGERPON_SPECIES_INFO\(([^)]*)\)", block)
        if call and macro:
            parameters = [part.strip() for part in macro.group(1).split(",")]
            arguments = [part.strip() for part in call.group(1).split(",")]
            if len(parameters) == len(arguments):
                substitutions = dict(zip(parameters, arguments))
                body = re.sub(r"\b(" + "|".join(map(re.escape, parameters)) + r")\b",
                              lambda token: substitutions[token.group()], macro_body)
        record = {
            "symbol": name,
            "hp": one(r"\.baseHP\s*=\s*(\d+)", body),
            "attack": one(r"\.baseAttack\s*=\s*(\d+)", body),
            "defense": one(r"\.baseDefense\s*=\s*(\d+)", body),
            "speed": one(r"\.baseSpeed\s*=\s*(\d+)", body),
            "sp_attack": one(r"\.baseSpAttack\s*=\s*(\d+)", body),
            "sp_defense": one(r"\.baseSpDefense\s*=\s*(\d+)", body),
            "catch_rate": one(r"\.catchRate\s*=\s*(\d+)", body),
            "exp_yield": one(r"\.expYield\s*=\s*(\d+)", body),
            "egg_cycles": one(r"\.eggCycles\s*=\s*(\d+)", body),
        }
        types = re.search(r"\.types\s*=\s*MON_TYPES\(([^)]*)\)", body)
        record["types"] = [t.strip().removeprefix("TYPE_") for t in types.group(1).split(",") if t.strip()] if types else None
        gender = re.search(r"\.genderRatio\s*=\s*([A-Z_]+(?:\([\d.]+\))?)", body)
        record["gender_ratio"] = percent_female(gender.group(1)) if gender else None
        growth = re.search(r"\.growthRate\s*=\s*GROWTH_([A-Z_]+)", body)
        record["growth"] = GROWTH.get(growth.group(1)) if growth else None
        groups = re.search(r"\.eggGroups\s*=\s*MON_EGG_GROUPS\(([^)]*)\)", body)
        record["egg_groups"] = ([EGG_GROUPS.get(g.strip().removeprefix("EGG_GROUP_"))
                                 for g in groups.group(1).split(",") if g.strip()] if groups else None)
        friend = re.search(r"\.friendship\s*=\s*([A-Z_0-9]+)", body)
        record["friendship"] = friendship_value(friend.group(1)) if friend else None
        dex = re.search(r"\.natDexNum\s*=\s*NATIONAL_DEX_([A-Z0-9_]+)", body)
        record["dex_symbol"] = dex.group(1) if dex else None
        abilities = re.search(r"\.abilities\s*=\s*\{\s*([^}]*)\}", body)
        record["abilities"] = [a.strip() for a in abilities.group(1).split(",") if a.strip()] if abilities else None
        ev = {}
        for field, value in re.findall(r"\.evYield_([A-Za-z]+)\s*=\s*(\d+)", body):
            ev[field] = int(value)
        record["ev"] = ev
        parsed[name] = record
    return parsed


def numeric(pattern, block):
    """Read literals or the pinned Champions numeric branch; retain expressions."""
    match = re.search(pattern, block)
    if not match:
        return None, None
    raw = match.group(1).strip()
    if re.fullmatch(r"-?\d+", raw):
        return int(raw), None
    champions = re.fullmatch(
        r"B_UPDATED_MOVE_DATA\s*(?:>=|==)\s*GEN_CHAMPIONS\s*\?\s*(-?\d+)\s*:\s*-?\d+", raw)
    if champions:
        return int(champions.group(1)), raw
    return None, raw


def parse_moves(text):
    entries = parse_entries(text, r"\[(MOVE_[A-Z0-9_]+)\]\s*=\s*")
    parsed = {}
    for name, block in entries.items():
        body = strip_strings(block)
        label = re.search(r'\.name\s*=\s*COMPOUND_STRING\("([^"]*)"\)', block)
        record = {"symbol": name, "english_name": label.group(1) if label else None,
                  "effect": (lambda m: m.group(1) if m else None)(re.search(r"\.effect\s*=\s*([A-Z0-9_]+)", body)),
                  "type": (lambda m: m.group(1).removeprefix("TYPE_") if m else None)(re.search(r"\.type\s*=\s*TYPE_([A-Z_]+)", body)),
                  "category": (lambda m: CATEGORY.get(m.group(1)) if m else None)(re.search(r"\.category\s*=\s*([A-Z_]+)", body)),
                  "target": (lambda m: m.group(1) if m else None)(re.search(r"\.target\s*=\s*([A-Z0-9_]+)", body)),
                  "conditional": {}}
        for field, pattern in (("power", r"\.power\s*=\s*([^,\n]+)"),
                               ("accuracy", r"\.accuracy\s*=\s*([^,\n]+)"),
                               ("pp", r"\.pp\s*=\s*([^,\n]+)"),
                               ("priority", r"\.priority\s*=\s*([^,\n]+)")):
            value, expression = numeric(pattern, body)
            record[field] = value
            if expression:
                record["conditional"][field] = expression.strip()
        parsed[name] = record
    return parsed


def parse_named(text, pattern, name_re):
    entries = parse_entries(text, pattern)
    parsed = {}
    for symbol, block in entries.items():
        body = strip_strings(block)
        match = re.search(name_re, block)
        parsed[symbol] = {"symbol": symbol, "english_name": match.group(1) if match else None,
                          "body": body}
    return parsed


def parse_abilities(text):
    parsed = parse_named(text, r"\[(ABILITY_[A-Z0-9_]+)\]\s*=\s*", r'\.name\s*=\s*(?:COMPOUND_STRING|_)\("([^"]*)"\)')
    for record in parsed.values():
        record["description"] = (lambda m: m.group(1) if m else None)(
            re.search(r'\.description\s*=\s*COMPOUND_STRING\("([^"]*)"\)', record["body"]))
    return parsed


def parse_items(text):
    parsed = parse_named(text, r"\[(ITEM_[A-Z0-9_]+)\]\s*=\s*", r'\.name\s*=\s*ITEM_NAME\("([^"]*)"\)')
    for record in parsed.values():
        record["price"] = one(r"\.price\s*=\s*(\d+)", record["body"])
        record["hold_effect"] = (lambda m: m.group(1) if m else None)(
            re.search(r"\.holdEffect\s*=\s*([A-Z0-9_]+)", record["body"]))
    return parsed


# ---------------------------------------------------------------------------
# CSV dataset
# ---------------------------------------------------------------------------

def read_csv(name):
    path = DATASET / name
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def work_code(text):
    """Classify the source work so callers can filter base/DLC/Champions."""
    text = text or ""
    if text.startswith("宝可梦 朱/紫"):
        return "base"
    if "碧之假面" in text:
        return "dlc1"
    if "蓝之圆盘" in text:
        return "dlc2"
    if "Champions" in text:
        return "champions"
    return "related"


def key_from_english(name):
    return re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")


def split_types(value):
    return [part.strip().upper() for part in (value or "").split("|") if part.strip()]


def species_fields(entry):
    """Translate parsed C fields into the tool's engine field shape."""
    if not entry:
        return None, ["no matching species entry in the pinned header"]
    missing = []
    stats = [entry["hp"], entry["attack"], entry["defense"], entry["speed"],
             entry["sp_attack"], entry["sp_defense"]]
    if any(value is None for value in stats):
        missing.append("base stats")
    fields = {"stats": stats} if not missing else None
    groups = entry.get("egg_groups") or []
    if not groups:
        missing.append("egg groups")
    elif len(groups) == 1:
        # Native single-group records repeat the group instead of storing 0.
        groups = [groups[0], groups[0]]
    for label, source in (("catch_rate", "catch_rate"), ("exp_yield", "exp_yield"),
                          ("gender_ratio", "gender_ratio"), ("egg_cycles", "egg_cycles"),
                          ("friendship", "friendship"), ("growth", "growth")):
        if entry.get(source) is None:
            missing.append(label)
    if fields is not None:
        for label in ("catch_rate", "exp_yield", "gender_ratio", "egg_cycles", "friendship", "growth"):
            if entry.get(label) is not None:
                fields[label] = entry[label]
        if groups:
            fields["egg_groups"] = groups
        if entry.get("exp_yield") is not None and entry["exp_yield"] > 255:
            # The engine stores experience yield in one byte. Keep the source
            # number for review instead of silently clamping it away.
            entry["source_exp_yield"] = entry["exp_yield"]
            fields["exp_yield"] = 255
        bitfield = 0
        for stat, count in (entry.get("ev") or {}).items():
            keyword = stat.upper()
            if keyword in EV_BITS:
                bitfield |= (count & 3) << EV_BITS[keyword]
        fields["ev_yield"] = bitfield
    return fields, missing


def build():
    species_header = SV / "src_data_pokemon_species_info_gen_9_families.h"
    moves_header = SV / "src_data_moves_info.h"
    abilities_header = SV / "src_data_abilities.h"
    items_header = SV / "src_data_items.h"

    family_paths = [f"src/data/pokemon/species_info/gen_{gen}_families.h" for gen in (1, 2, 5, 8)]
    upstream_provenance = json.loads((UPSTREAM / "provenance.json").read_text(encoding="utf-8"))
    if upstream_provenance.get("commit") != COMMIT:
        raise ValueError("Supplemental species sources must use the pinned reference commit")
    expected_hashes = {row["path"]: row["sha256"] for row in upstream_provenance["files"]}
    c_species = parse_species(species_header.read_text(encoding="utf-8", errors="replace"))
    for relative in family_paths:
        path = UPSTREAM / relative
        if sha256(path) != expected_hashes.get(relative):
            raise ValueError(f"Supplemental species source hash mismatch: {relative}")
        c_species.update(parse_species(path.read_text(encoding="utf-8")))
    c_moves = parse_moves(moves_header.read_text(encoding="utf-8", errors="replace"))
    c_abilities = parse_abilities(abilities_header.read_text(encoding="utf-8", errors="replace"))
    c_items = parse_items(items_header.read_text(encoding="utf-8", errors="replace"))

    curated = {}
    curated_path = ROOT / "src" / "gba_tool" / "data" / "scarlet_violet.json"
    if curated_path.exists():
        prior = json.loads(curated_path.read_text(encoding="utf-8-sig"))
        curated = {row["key"]: row for row in prior.get("species", [])}

    species_csv = read_csv("01-pokemon.csv")
    abilities_csv = read_csv("02-abilities.csv")
    moves_csv = read_csv("03-moves.csv")
    items_csv = read_csv("04-items.csv")
    forms_csv = read_csv("05-forms.csv")
    mega_csv = read_csv("06-mega-evolution.csv")
    changes_csv = read_csv("07-battle-changes.csv")

    by_dex = {}
    for symbol, entry in c_species.items():
        dex_symbol = entry.get("dex_symbol")
        if dex_symbol is not None:
            by_dex.setdefault(dex_symbol, []).append(symbol)
    dex_order = re.findall(r"^\s*NATIONAL_DEX_([A-Z0-9_]+)\s*,",
                           (SV / "include_constants_pokedex.h").read_text(encoding="utf-8"), re.M)
    if len(dex_order) != 1026 or dex_order[0] != "NONE":
        raise ValueError("Pinned national dex enumeration is not the reviewed 0..1025 sequence")

    species_rows, warnings = [], []
    for row in species_csv:
        english = (row.get("name_en") or "").strip()
        key = key_from_english(english)
        dex = int(row["national_dex_no"]) if row.get("national_dex_no") else None
        dex_symbol = _dex_symbol(english, by_dex)
        if dex_symbol is not None and (dex is None or not 0 <= dex < len(dex_order)
                                       or dex_order[dex] != dex_symbol):
            raise ValueError(f"Species name/national dex mismatch: {english} / {dex}")
        candidates = by_dex.get(dex_symbol, []) if dex_symbol is not None else []
        symbol = candidates[0] if candidates else None
        entry = c_species.get(symbol) if symbol else None
        fields, missing = species_fields(entry)
        curated_row = curated.get(key)
        evolution = curated_row.get("evolution_reference") if curated_row else None
        type_names = split_types(row.get("types")) or (entry.get("types") if entry else [])
        unmapped = [name for name in type_names if name not in TYPES]
        if unmapped:
            missing.append("type " + "/".join(unmapped) + " has no UE55 equivalent")
        abilities = [key_from_english(name) for name in (row.get("abilities") or "").split("|")
                     if name.strip()]
        record = {
            "key": key,
            "name": (row.get("name_zh") or "").strip() or english,
            "english_name": english,
            "national_dex": dex,
            "source_symbol": symbol,
            "work": work_code(row.get("source_work")),
            "type_names": type_names,
            "ability_slugs": abilities,
            "fields": fields,
            "source_exp_yield": (entry or {}).get("source_exp_yield"),
            "missing_fields": missing,
            "evolution_reference": evolution,
            "status": "writable" if fields is not None and not missing else "catalog",
            "notes": [],
        }
        if curated_row:
            record["notes"].append("进化关系沿用人工核验条目 " + curated_row["key"])
        if fields is None or missing:
            record["notes"].append("本地固定来源未提供字段：" + "、".join(missing))
        species_rows.append(record)
        if record["status"] == "catalog":
            warnings.append(f"species {key}: catalog-only ({', '.join(missing) or 'unmapped type'})")

    move_rows = []
    moves_by_name = {key_from_english(entry["english_name"]): symbol
                     for symbol, entry in c_moves.items() if entry["english_name"]}
    for row in moves_csv:
        english = (row.get("name_en") or "").strip()
        key = key_from_english(english)
        symbol = moves_by_name.get(key)
        entry = c_moves.get(symbol) if symbol else None
        fields = None
        missing = []
        if entry and None not in (entry["power"], entry["accuracy"], entry["pp"], entry["priority"]):
            fields = {"power": entry["power"], "accuracy": entry["accuracy"],
                      "pp": entry["pp"], "priority": entry["priority"]}
        else:
            missing.extend(name for name in ("power", "accuracy", "pp", "priority")
                           if not entry or entry.get(name) is None)
        type_name = (entry or {}).get("type") or (row.get("type") or "").upper()
        if type_name not in TYPES:
            missing.append(f"type {type_name} has no UE55 equivalent")
        record = {
            "key": key, "name": (row.get("name_zh") or "").strip() or english,
            "english_name": english, "source_symbol": symbol,
            "source_enum_id": int(row["move_id"]) if row.get("move_id") else None,
            "work": work_code(row.get("source_work")),
            "fields": fields, "type_name": type_name,
            "category_name": (entry or {}).get("category"),
            "reference_effect": (entry or {}).get("effect"),
            "target": (entry or {}).get("target"),
            "conditional": (entry or {}).get("conditional") or {},
            "source_value_selection": {field: "GEN_CHAMPIONS"
                                       for field in (entry or {}).get("conditional", {})
                                       if entry.get(field) is not None},
            "missing_fields": missing,
            "status": "writable" if fields is not None and not missing else "catalog",
            "notes": [],
        }
        if record["conditional"]:
            record["notes"].append("上游版本条件保留原文；可解析数值采用 GEN_CHAMPIONS 分支：" +
                                   "；".join(f"{k}={v}" for k, v in record["conditional"].items()))
        if record["status"] == "writable":
            record["notes"].append("数值可写入；效果需映射到本 ROM 已核实的原生模板，不写上游 EFFECT_ 编号")
        move_rows.append(record)

    ability_rows = []
    abilities_by_name = {key_from_english(entry["english_name"]): symbol
                         for symbol, entry in c_abilities.items() if entry["english_name"]}
    for row in abilities_csv:
        english = (row.get("name_en") or "").strip()
        key = key_from_english(english)
        symbol = abilities_by_name.get(key)
        record = {
            "key": key, "name": (row.get("name_zh") or "").strip() or english,
            "english_name": english, "source_symbol": symbol,
            "source_enum_id": int(row["ability_id"]) if row.get("ability_id") else None,
            "work": work_code(row.get("source_work")),
            "rule": (row.get("effect_en") or "").strip(),
            "native_effect": ("earth_eater" if key == "earth_eater" else
                              "existing_sharpness_79" if key == "sharpness" else None),
            "status": "inert" if key != "earth_eater" else "writable",
            "notes": [],
        }
        record["notes"].append(
            "原 ROM 已有编号 79 的锋锐，切割招式威力提升 1.5 倍；新增占位编号没有此效果"
            if key == "sharpness" else
            "沿用已实现的原生 earth_eater 适配" if key == "earth_eater" else
            "新增占位编号仅有名称与说明，不产生战斗效果；原 ROM 同名特性需另行核查")
        ability_rows.append(record)

    item_rows = []
    items_by_name = {key_from_english(entry["english_name"]): symbol
                     for symbol, entry in c_items.items() if entry["english_name"]}
    used_item_keys = set()
    for row in items_csv:
        english = (row.get("name_en") or "").strip()
        key = key_from_english(english)
        # A handful of names repeat (the Scarlet/Violet books). Keep the key
        # unique instead of silently dropping a record.
        unique, suffix = key, 2
        while unique in used_item_keys:
            unique = f"{key}_{suffix}"
            suffix += 1
        used_item_keys.add(unique)
        key = unique
        symbol = items_by_name.get(key_from_english(english))
        entry = c_items.get(symbol) if symbol else None
        price = entry.get("price") if entry else None
        record = {
            "key": key, "record_id": (row.get("record_id") or "").strip(),
            "name": (row.get("name_zh") or "").strip() or english,
            "english_name": english, "source_symbol": symbol,
            "work": work_code(row.get("source_work")),
            "price": price,
            "use": (row.get("effect_en") or "").strip(),
            "hold_effect": entry.get("hold_effect") if entry else None,
            "status": "placeholder",
            "notes": ["道具携带效果在本 ROM 未实现；只能按占位模板写入名称/说明/价格"],
        }
        item_rows.append(record)

    def pass_through(rows, fields):
        return [{field: (row.get(field) or "").strip() for field in fields} for row in rows]

    # Legacy abilities have no English-to-Chinese source of their own. The only
    # trustworthy pairs come from the curated entries, whose Chinese names were
    # verified against this ROM: pair them by position, and only when the number
    # of distinct Chinese names equals the number of English slugs. Pairs that
    # collide (two slugs claiming one Chinese name) are dropped: the collision
    # proves the positional join cannot be trusted for that name.
    ability_aliases, claims = {}, {}
    for row in species_rows:
        curated_row = curated.get(row["key"])
        if not curated_row:
            continue
        slugs = row.get("ability_slugs") or []
        names = [name for name in curated_row.get("ability_names", []) if name]
        unique = list(dict.fromkeys(names))
        if slugs and len(unique) == len(slugs):
            for slug, name in zip(slugs, unique):
                ability_aliases.setdefault(slug, name)
    for slug, name in ability_aliases.items():
        claims.setdefault(name, set()).add(slug)
    ambiguous = {slug for slug, name in ability_aliases.items() if len(claims[name]) > 1}
    ability_aliases = {slug: name for slug, name in ability_aliases.items() if slug not in ambiguous}

    official_ids = {}
    abilities_constants = SV / "include_constants_abilities.h"
    for symbol, value in re.findall(r"ABILITY_([A-Z0-9_]+)\s*=\s*(\d+)",
                                    abilities_constants.read_text(encoding="utf-8", errors="replace")):
        official_ids.setdefault(key_from_english(symbol), int(value))

    pack = {
        "format": "gba-reference-pack-2",
        "generation": 9,
        "scope": {
            "works": ["宝可梦 朱/紫 本体", "零之秘宝·前篇 碧之假面", "零之秘宝·后篇 蓝之圆盘",
                      "Pokémon Champions"],
            "counts": {"species": len(species_rows), "moves": len(move_rows),
                       "abilities": len(ability_rows), "items": len(item_rows),
                       "forms": len(forms_csv), "mega": len(mega_csv), "changes": len(changes_csv)},
            "writable": {name: sum(1 for row in rows if row.get("status") == "writable")
                         for name, rows in (("species", species_rows), ("moves", move_rows),
                                            ("abilities", ability_rows), ("items", item_rows))},
        },
        "source": {"repository": REPOSITORY, "commit": COMMIT, "retrieved": "2026-11-15",
                   "move_numeric_ruleset": "GEN_CHAMPIONS",
                   "species_path": "src/data/pokemon/species_info/gen_9_families.h",
                   "supplemental_species_paths": family_paths,
                   "moves_path": "src/data/moves_info.h",
                   "abilities_path": "src/data/abilities.h",
                   "items_path": "src/data/items.h"},
        "provenance": {
            "reference_files": {path.name: sha256(path) for path in sorted(SV.glob("*.h"))},
            "supplemental_reference_files": {relative: sha256(UPSTREAM / relative)
                                             for relative in family_paths},
            "dataset_files": {path.name: sha256(path) for path in sorted(DATASET.glob("*.csv"))},
            "builder": "scripts/build_gen9_pack.py",
        },
        "notes": [
            "本包是只读事实资料，不是 ROM 布局或写入授权。",
            "全国图鉴号与上游枚举号只作参考，绝不当作本 ROM 内部编号。",
            "字段缺失一律留空并列入 missing_fields；status=catalog 的条目不能写入 ROM。",
            "本包不含精灵图、图标、叫声与图鉴原文；图鉴文本表只有 906 条，朱紫图鉴号越界。",
            "形态没有独立引擎表：forms 只作登记与类型差异说明，不能实现形态变化。",
        ],
        "species": species_rows,
        "moves": move_rows,
        "abilities": ability_rows,
        "items": item_rows,
        "ability_aliases": dict(sorted(ability_aliases.items())),
        "ability_official_ids": dict(sorted(official_ids.items())),
        "forms": pass_through(forms_csv, ["record_id", "name_zh", "name_en", "form_name_zh",
                                          "form_kind", "is_difference_form", "base_species_zh",
                                          "national_dex_no", "is_default_form", "is_battle_only",
                                          "is_mega", "types", "type_difference_from_default",
                                          "in_scope", "source_work"]),
        "mega": pass_through(mega_csv, ["record_id", "name_zh", "name_en", "base_species_zh",
                                        "national_dex_no", "is_new_in_gen9", "is_z_mega",
                                        "types_before", "types_after", "ability_after",
                                        "mega_stone_en", "mega_stone_zh", "in_champions",
                                        "source_work"]),
        "changes": pass_through(changes_csv, ["record_id", "name_en", "change_type", "version",
                                              "subject", "before", "after", "source_work"]),
    }
    return pack, warnings


def _dex_symbol(english, by_dex):
    """Find the C entry whose national-dex symbol matches this English name."""
    guess = re.sub(r"[^A-Z0-9]+", "_", english.upper()).strip("_")
    return guess if guess in by_dex else None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    pack, warnings = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(pack, ensure_ascii=False, separators=(",", ":")) + "\n",
                   encoding="utf-8")
    counts = pack["scope"]["counts"]
    print(json.dumps({"output": str(OUT), "bytes": OUT.stat().st_size, "counts": counts,
                      "writable": pack["scope"]["writable"],
                      "catalog_only": {name: counts[name] - pack["scope"]["writable"][name]
                                       for name in ("species", "moves", "abilities")}},
                     ensure_ascii=False, indent=2))
    if warnings:
        print(f"// {len(warnings)} entries are catalog-only; first five:", file=sys.stderr)
        for line in warnings[:5]:
            print("//   " + line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
