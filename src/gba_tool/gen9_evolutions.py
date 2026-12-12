"""Pinned SV evolution evidence and conservative, atomic UE55 translation.

Only the complete conditions proved by the native audit are admitted. External
species/item/move enums are evidence, never values written into the ROM.
"""

import csv
import hashlib
import io
import json
from pathlib import Path
import re
import struct

from .gen9_learnsets import COMMIT, LEARNSETS_PATH, LEARNSETS_SHA256, _checked, resolve_moves
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROOT = Path(__file__).resolve().parents[2]
PROVENANCE_PATH = ROOT / "references/ue56-pokeapi/evolution-sources-provenance.json"
PROVENANCE_SHA256 = "15c83f63239c8290148c5c39dc9f4317243c92a8f05274ea82a760002f41db93"
TRANSLATION_COMMIT = "e4f981e5cb03c1fe33d436b1ee8e1197fbb0af84"
DIRECT = "direct"
NEW_MECHANISM = "needs_new_mechanism"
UNCONFIRMED = "unconfirmed"
_FORM_KEYS = {"SPECIES_OINKOLOGNE_F": "oinkologne", "SPECIES_MAUSHOLD_THREE": "maushold",
              "SPECIES_MAUSHOLD_FOUR": "maushold"}
_ITEMS = {"ITEM_FIRE_STONE", "ITEM_THUNDER_STONE", "ITEM_ICE_STONE",
          "ITEM_AUSPICIOUS_ARMOR", "ITEM_MALICIOUS_ARMOR", "ITEM_UNREMARKABLE_TEACUP"}


def _csv(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def _split(text):
    """Split commas only outside nested C macro arguments and initializers."""
    result, start, stack = [], 0, []
    for index, char in enumerate(text):
        if char in "({":
            stack.append(char)
        elif char in ")}":
            if not stack or stack.pop() != (
                    "(" if char == ")" else "{"):
                raise RomError("Unbalanced pinned evolution expression")
        elif char == "," and not stack:
            result.append(text[start:index].strip())
            start = index + 1
    if stack:
        raise RomError("Unbalanced pinned evolution expression")
    result.append(text[start:].strip())
    return result


def _branches(raw):
    if not raw.startswith("EVOLUTION(") or not raw.endswith(")"):
        raise RomError("Unknown pinned evolution initializer")
    branches = []
    for branch in _split(raw[len("EVOLUTION("):-1]):
        if not branch.startswith("{") or not branch.endswith("}"):
            raise RomError("Unknown pinned evolution branch")
        parts = _split(branch[1:-1])
        if len(parts) not in (3, 4):
            raise RomError("Pinned evolution branch has unrepresented fields")
        conditions = []
        if len(parts) == 4:
            value = parts[3]
            if not value.startswith("CONDITIONS(") or not value.endswith(")"):
                raise RomError("Unknown pinned evolution conditions")
            for condition in _split(value[len("CONDITIONS("):-1]):
                if not condition.startswith("{") or not condition.endswith("}"):
                    raise RomError("Unknown pinned evolution condition initializer")
                conditions.append(_split(condition[1:-1]))
        branches.append({"method": parts[0], "parameter": parts[1],
                         "target_symbol": parts[2], "conditions": conditions, "raw": branch})
    return branches


def _classify(row, branch):
    method, parameter, conditions = branch["method"], branch["parameter"], branch["conditions"]
    if row["key"] == "finizen":
        return NEW_MECHANISM, None, "Pinned PokeAPI SV row 499 requires multiplayer; the port's plain level-38 expression omits it."
    if row["key"] == "greavard":
        return UNCONFIRMED, None, "Pinned source TIME_NIGHT is 20:00-05:59; UE55 method19 is 18:00-05:59. No exact time translation is authorized."
    if method == "EVO_LEVEL" and parameter.isdecimal() and not conditions and 1 <= int(parameter) <= 100:
        return DIRECT, 4, "Complete unconditional level threshold maps to native method4."
    if (method == "EVO_LEVEL" and parameter == "18"
            and conditions in ([["IF_GENDER", "MON_MALE"]], [["IF_GENDER", "MON_FEMALE"]])
            and row["key"] == "lechonk"):
        return DIRECT, 22 if conditions[0][1] == "MON_MALE" else 23, "Keep both explicit male/female targets and the level-18 threshold."
    if (method == "EVO_LEVEL" and parameter == "0" and row["key"] == "dipplin"
            and conditions == [["IF_KNOWS_MOVE", "MOVE_DRAGON_CHEER"]]):
        return DIRECT, 16, "Native method16 checks the four current move slots at level-up; caller must supply the actual Dragon Cheer ID."
    if method == "EVO_ITEM" and not conditions:
        if parameter in {"ITEM_FIRE_STONE", "ITEM_THUNDER_STONE", "ITEM_ICE_STONE"}:
            return DIRECT, 7, "Existing stone identity, field callback and item-effect route must still pass current-ROM preflight."
        if parameter in _ITEMS:
            return NEW_MECHANISM, None, "New Armor/Teacup needs an audited item-use route; the native effect interpreter rejects item IDs above178."
    if any(condition[0] == "IF_MIN_OVERWORLD_STEPS" for condition in conditions):
        return NEW_MECHANISM, None, "Preserve the 1000-step counter and level-up condition; no equivalent audited UE55 method."
    if method == "EVO_LEVEL_BATTLE_ONLY":
        return NEW_MECHANISM, None, "Needs battle-only level-up and form selection. Source uses PID%100; pinned SV metadata specifies EC%100, which is a separate unresolved identity difference."
    if any(condition[0] == "IF_BAG_ITEM_COUNT" for condition in conditions):
        return NEW_MECHANISM, None, "Needs the exact 999-coin bag-count condition and consumption semantics; no equivalent audited UE55 method."
    return UNCONFIRMED, None, "Complete source conditions have no proven exact UE55 translation."


def _references():
    provenance = json.loads(_checked(PROVENANCE_PATH, PROVENANCE_SHA256))
    data = {entry["path"]: _checked(ROOT / entry["path"], entry["sha256"])
            for entry in provenance["files"]}
    source = json.loads(_checked(LEARNSETS_PATH, LEARNSETS_SHA256))
    if source.get("commit") != COMMIT or source.get("format") != "ue56-raw-learnsets-1":
        raise RomError("Evolution source commit or format differs")
    species = {row["source_symbol"]: row.copy() for row in source["species"]}
    names = {int(row["national_dex_no"]): row["name_zh"]
             for row in _csv(data["references/sv-champions/data/01-pokemon.csv"])}
    for row in species.values():
        row["name_zh"] = names[row["national_dex"]]
    for symbol, key in _FORM_KEYS.items():
        if symbol not in species:
            base = next(row for row in species.values() if row["key"] == key)
            species[symbol] = {**base, "source_symbol": symbol, "evolutions_raw": None}
    evidence = json.loads(data["artifacts/ue56-evolution-native-audit.json"])
    if evidence["source_sha256"] != VERIFIED_SHA256:
        raise RomError("Evolution native evidence source ROM differs")
    rows = []
    api = _csv(data["references/ue56-pokeapi/pokemon_evolution.csv"])
    for row in source["species"]:
        if not row["evolutions_raw"]:
            continue
        path = row["source_path"]
        header = _checked(ROOT / "references/ue56-upstream" / path, source["source_sha256"][path]).decode("utf-8")
        start = header.index("[" + row["source_symbol"] + "]")
        next_species = re.search(r"\n\s*\[SPECIES_", header[start + 1:])
        end = start + 1 + next_species.start() if next_species else len(header)
        if row["evolutions_raw"] not in header[start:end]:
            raise RomError("Derived evolution differs from pinned species block: " + row["source_symbol"])
        branches = _branches(row["evolutions_raw"])
        for branch in branches:
            status, method, reason = _classify(row, branch)
            target = species.get(branch["target_symbol"])
            if target is None:
                raise RomError("Missing pinned target species identity: " + branch["target_symbol"])
            api_rows = [entry for entry in api if entry["evolved_species_id"] == str(target["national_dex"])
                        and int(entry["version_group_id"] or 0) >= 25]
            if not api_rows:
                raise RomError("Missing independent pinned SV evolution evidence: " + branch["target_symbol"])
            branch.update(status=status, native_method=method, reason=reason,
                          target_national_dex=target["national_dex"], pokeapi_rows=api_rows)
        statuses = {branch["status"] for branch in branches}
        status = (DIRECT if statuses == {DIRECT} else UNCONFIRMED if UNCONFIRMED in statuses else NEW_MECHANISM)
        rows.append({"source_symbol": row["source_symbol"], "key": row["key"],
                     "national_dex": row["national_dex"], "source_path": path,
                     "source_sha256": source["source_sha256"][path],
                     "source_line": header[:header.index(row["evolutions_raw"], start)].count("\n") + 1,
                     "raw": row["evolutions_raw"], "status": status, "branches": branches})
    if len(rows) != 40 or sum(len(row["branches"]) for row in rows) != 43:
        raise RomError("Pinned 120-species evolution inventory differs from 40 expressions/43 branches")
    item_source = data["references/scarlet-violet/src_data_items.h"].decode("utf-8")
    item_names = _csv(data["references/ue56-pokeapi/item_names.csv"])
    items = {}
    for symbol in sorted(_ITEMS):
        match = re.search(r"\[" + symbol + r"\]\s*=\s*\{\s*\.name\s*=\s*ITEM_NAME\(\"([^\"]+)\"\)", item_source)
        if not match:
            raise RomError("Missing pinned source item name: " + symbol)
        english = match.group(1)
        external_ids = {row["item_id"] for row in item_names
                        if row["local_language_id"] == "9" and row["name"].casefold() == english.casefold()}
        chinese = {row["name"] for row in item_names
                   if row["local_language_id"] == "12" and row["item_id"] in external_ids}
        if len(external_ids) != 1 or len(chinese) != 1:
            raise RomError("Ambiguous pinned item English-to-Chinese identity: " + symbol)
        items[symbol] = {"english_name": english, "name_zh": next(iter(chinese)),
                         "pokeapi_metadata_id": next(iter(external_ids))}
    # Independently compare every admitted complete condition with SV metadata.
    # These external IDs are used only for this source-to-source comparison.
    ignored = {"id", "evolved_species_id", "version_group_id", "is_default"}
    for row in rows:
        for branch in row["branches"]:
            if branch["status"] != DIRECT:
                continue
            method = branch["native_method"]
            if method == 7:
                expected = {"evolution_trigger_id": "3",
                            "trigger_item_id": items[branch["parameter"]]["pokeapi_metadata_id"]}
            elif method == 16:
                expected = {"evolution_trigger_id": "1", "known_move_id": "913"}
            else:
                expected = {"evolution_trigger_id": "1", "minimum_level": branch["parameter"]}
                if method in (22, 23):
                    expected.update(gender_id="2" if method == 22 else "1",
                                    evolved_pokemon_form_id="916" if method == 22 else "10423")
            matches = [entry["id"] for entry in branch["pokeapi_rows"] if
                       {key: value for key, value in entry.items()
                        if key not in ignored and value not in ("", "0")} == expected]
            if len(matches) != 1:
                raise RomError("Complete source evolution conditions differ from pinned SV metadata: " + row["source_symbol"])
            branch["matched_pokeapi_row_ids"] = matches
    return species, rows, items, evidence, provenance


def audit_evolutions():
    """Read source and native evidence; report every branch including refusals."""
    _, rows, items, evidence, provenance = _references()
    return {"format": "ue56-evolution-audit-1", "commit": COMMIT,
            "translation_commit": TRANSLATION_COMMIT, "source_rom_sha256": VERIFIED_SHA256,
            "expression_count": len(rows), "branch_count": sum(len(row["branches"]) for row in rows),
            "expression_counts": {status: sum(row["status"] == status for row in rows)
                                  for status in (DIRECT, NEW_MECHANISM, UNCONFIRMED)},
            "branch_counts": {status: sum(branch["status"] == status for row in rows for branch in row["branches"])
                              for status in (DIRECT, NEW_MECHANISM, UNCONFIRMED)},
            "scope": "Outgoing expressions of the 120 selected new species only; existing-species-to-new-species edges are outside this inventory.",
            "policy": "All source branches and conditions retained. All ROM IDs must be supplied explicitly and checked in the current project. No external enums are written.",
            "direct_definition": "An exact native mechanism exists, subject to current-project preflight. This does not assert that all target forms, move records or gameplay behavior are already installed.",
            "runtime_dependencies": ["Lechonk requires distinct explicitly allocated male and female Oinkologne records; the 120-species selection contains only its male source symbol.",
                                     "Dipplin requires the actual installed and correctly named Dragon Cheer move ID; an allocation position is insufficient.",
                                     "Existing Fire/Thunder/Ice Stone callback, pocket/type and effect bytes must still match the audited current ROM route."],
            "night": {"source": "TIME_NIGHT; OW_TIMES_OF_DAY=GEN_LATEST; 20<=hour or hour<6",
                      "native": "method19; 18<=hour or hour<=5", "import": "refused"},
            "native_validation": {"path": "artifacts/ue56-evolution-native-audit.json",
                                  "cpu_case_count": len(evidence["cpu"]["cases"]),
                                  "limitations": evidence["limitations"]},
            "sources": provenance["files"], "item_identities": items, "expressions": rows}


def _guard(project, evidence):
    if (project.adapter.id != "ultimate-emerald-55"
            or hashlib.sha256(project.rom.source).hexdigest() != VERIFIED_SHA256):
        raise RomError("Evolution import requires the fingerprint-verified UE55 source")
    for name, entry in evidence["byte_evidence"].items():
        at, end = int(entry["start"], 16), int(entry["end_exclusive"], 16)
        actual = project.rom.read(at, end - at)
        expected = bytes.fromhex(entry["hex"])
        if name == 'item_effect_id_limit' and actual != expected:
            from .evolution_items import _installed, validate
            if _installed(project.rom) and not validate(project) and actual[8:] == expected[8:]:
                continue
        if actual != expected:
            raise RomError("Native evolution/item-use implementation changed: " + name)
    at = 0x1F081C4
    actual = project.rom.read(at, 35 * 4)
    original = project.rom.source[at:at + 35 * 4]
    from .greavard_night import validate as validate_night
    from .gimmighoul_evolution import validate as validate_coin
    if (actual[:4 * 4] != original[:4 * 4]
            or actual[5 * 4:19 * 4] != original[5 * 4:19 * 4]
            or actual[20 * 4:] != original[20 * 4:]
            or validate_night(project) or validate_coin(project)):
        raise RomError("Native evolution dispatcher changed")


def _actual_species(project, symbol, mapping, identities):
    if symbol not in mapping:
        raise RomError("Missing explicit actual species ID: " + symbol)
    target = mapping[symbol]
    if type(target) is not int or target < 1200 or target > 65535:
        raise RomError("Actual species ID must be an allocated new UE55 species: " + symbol)
    row = project.adapter.get_record("species", target)
    if row["name"].strip() != identities[symbol]["name_zh"]:
        raise RomError("Actual species ID name differs from pinned identity: " + symbol)
    expected_gender = {"SPECIES_OINKOLOGNE_M": 0, "SPECIES_OINKOLOGNE_F": 254}.get(symbol)
    if expected_gender is not None and row["gender_ratio"] != expected_gender:
        raise RomError("Oinkologne target form gender ratio differs from pinned form: " + symbol)
    return target


def _actual_item(project, symbol, mapping, identities, evidence):
    if symbol not in mapping or type(mapping[symbol]) is not int:
        raise RomError("Missing explicit actual evolution item ID: " + symbol)
    target = mapping[symbol]
    record = project.adapter.get_record("items", target)
    if record["name"].strip() != identities[symbol]["name_zh"]:
        raise RomError("Actual item ID name differs from pinned identity: " + symbol)
    stones = [row for row in evidence["existing_stones"] if row["item_id"] == target
              and row["name"] == record["name"].strip()]
    if len(stones) != 1 or not 13 <= target <= 178:
        raise RomError("Actual evolution item has no audited native item-use route: " + symbol)
    item_at = project.adapter.catalogs._item_offset() + target * 44
    callback = struct.unpack("<I", project.rom.read(item_at + 28, 4))[0]
    effect = project.rom.pointer(0x31E58C + (target - 13) * 4)
    if (callback != int(stones[0]["field_callback"], 16)
            or record["item_type"] != 1 or record["pocket"] != 1
            or project.rom.read(effect, 6).hex() != stones[0]["effect_first6_hex"]):
        raise RomError("Current evolution-stone use route differs from audited native behavior: " + symbol)
    return target


def _prepare(project, source_symbols, actual_species, actual_items, actual_moves):
    if (not isinstance(source_symbols, (list, tuple, set)) or not source_symbols
            or any(not isinstance(symbol, str) for symbol in source_symbols)
            or len(set(source_symbols)) != len(source_symbols)):
        raise RomError("Evolution import requires unique selected upstream species symbols")
    species, rows, items, evidence, _ = _references()
    _guard(project, evidence)
    if (not isinstance(actual_species, dict) or set(actual_species) - set(species)
            or any(type(value) is not int for value in actual_species.values())
            or len(set(actual_species.values())) != len(actual_species)):
        raise RomError("Actual species mapping requires known symbols and unique integer IDs, including distinct form targets")
    actual_items = {} if actual_items is None else actual_items
    actual_moves = {} if actual_moves is None else actual_moves
    if not isinstance(actual_items, dict) or set(actual_items) - set(items):
        raise RomError("Actual item mapping must use pinned source ITEM_* symbols")
    if not isinstance(actual_moves, dict) or set(actual_moves) - {"MOVE_DRAGON_CHEER"}:
        raise RomError("Actual evolution move mapping must use the required pinned MOVE_DRAGON_CHEER symbol")
    lookup = {row["source_symbol"]: row for row in rows}
    ready, refused = [], []
    for symbol in source_symbols:
        try:
            source = lookup.get(symbol)
            if source is None:
                raise RomError("No outgoing pinned evolution expression for selected symbol")
            if source["status"] != DIRECT:
                raise RomError("; ".join(dict.fromkeys(branch["reason"] for branch in source["branches"])))
            target_id = _actual_species(project, symbol, actual_species, species)
            evolutions = []
            for branch in source["branches"]:
                target = _actual_species(project, branch["target_symbol"], actual_species, species)
                if branch["native_method"] == 7:
                    parameter = _actual_item(project, branch["parameter"], actual_items, items, evidence)
                elif branch["native_method"] == 16:
                    if "MOVE_DRAGON_CHEER" not in actual_moves:
                        raise RomError("Missing explicit actual Dragon Cheer move ID")
                    resolved = resolve_moves(project, ["MOVE_DRAGON_CHEER"], actual_moves)
                    if resolved["refused"]:
                        raise RomError(resolved["refused"][0]["reason"])
                    parameter = resolved["resolved"]["MOVE_DRAGON_CHEER"]
                else:
                    parameter = int(branch["parameter"])
                evolutions.append({"method": branch["native_method"], "qualifier": 0,
                                   "parameter": parameter, "target": target, "auxiliary": 0})
            fields = {"evolutions": evolutions}
            project.adapter._validate_fields("evolutions", target_id, fields)
            at, slots = project.adapter._evolution_location(target_id)
            raw = b"".join(struct.pack("<BBHHH", *(row[key] for key in
                                 ("method", "qualifier", "parameter", "target", "auxiliary"))) for row in evolutions)
            raw += bytes(slots * 8 - len(raw))
            ready.append({"source_symbol": symbol, "target_id": target_id,
                          "fields": fields, "raw": raw, "offset": at, "source": source})
        except (RomError, KeyError, ValueError, struct.error) as error:
            refused.append({"source_symbol": symbol, "reason": str(error),
                            "source": lookup.get(symbol)})
    report = {"format": "ue56-evolution-plan-1", "applied": False,
              "source_commit": COMMIT, "source_rom_sha256": VERIFIED_SHA256,
              "ready": [{key: value for key, value in row.items() if key != "raw"} for row in ready],
              "refused": refused,
              "replacement_policy": "Replace all evolution slots only after every branch of every selected expression resolves; clear unused slots. No partial branch writes."}
    return ready, report


def plan_evolutions(project, source_symbols, actual_species, actual_items=None, actual_moves=None):
    """Read-only preflight; missing destinations/conditions refuse the expression."""
    return _prepare(project, source_symbols, actual_species, actual_items, actual_moves)[1]


def import_evolutions(project, source_symbols, actual_species, actual_items=None, actual_moves=None):
    """Apply a wholly resolved batch in one transaction and verify exact row bytes."""
    ready, report = _prepare(project, source_symbols, actual_species, actual_items, actual_moves)
    if report["refused"]:
        raise RomError("Evolution batch refused without writes: " + "; ".join(
            row["source_symbol"] + ": " + row["reason"] for row in report["refused"]))
    with project.rom.transaction("Import complete pinned SV evolution expressions"):
        for row in ready:
            project.adapter.update_record("evolutions", row["target_id"], row["fields"])
        for row in ready:
            if project.rom.read(row["offset"], len(row["raw"])) != row["raw"]:
                raise RomError("Evolution bytes differ after import: " + row["source_symbol"])
    report["applied"] = True
    return report
