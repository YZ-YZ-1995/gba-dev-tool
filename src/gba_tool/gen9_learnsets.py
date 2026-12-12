"""Resolve source move identities against this ROM before atomic learning import."""

import csv
import hashlib
import io
import json
from pathlib import Path
import struct

from .egg_expansion import MAX_PAYLOAD_WORDS, POINTERS as EGG_POINTERS, _validate_payload
from .rom import RomError


ROOT = Path(__file__).resolve().parents[2]
COMMIT = "201cbf9668b92cf66eabff8ba31aeef5314f6a1a"
TRANSLATION_COMMIT = "e4f981e5cb03c1fe33d436b1ee8e1197fbb0af84"
IDENTITIES_PATH = ROOT / "references/ue56-pokeapi/move-identities.json"
IDENTITIES_SHA256 = "50e5ebd063ac66d35e8f056ec6d1b3d02d9eb00a27cd2a6f37be0895e743aed6"
LEARNSETS_PATH = ROOT / "artifacts/ue56-learnsets.json"
LEARNSETS_SHA256 = "50965e956b42244400091296a4e4749da05dbacebcfb0368405987dc600931d5"
LEGACY_PATH = ROOT / "references/ue56-pokeapi/legacy-move-aliases.json"
LEGACY_SHA256 = "49420ef6dbd705703c58a0bf5d8c8e7e4ecb16b279aea83b42939c3542398dd9"
LEGACY_COMMIT = "e1644f7d31d9bd1cc32f652e4c3f773d92a2ead4"


def _checked(path, expected):
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise RomError(f"Cannot read pinned learning source {path}: {error}") from error
    if hashlib.sha256(data).hexdigest() != expected:
        raise RomError(f"Pinned learning source SHA-256 differs: {path}")
    return data


def _references():
    identities = json.loads(_checked(IDENTITIES_PATH, IDENTITIES_SHA256))
    learnsets = json.loads(_checked(LEARNSETS_PATH, LEARNSETS_SHA256))
    if (identities.get("format") != "ue56-move-identities-1"
            or identities["expansion"]["commit"] != COMMIT
            or identities["translations"]["commit"] != TRANSLATION_COMMIT
            or learnsets.get("format") != "ue56-raw-learnsets-1"
            or learnsets.get("commit") != COMMIT):
        raise RomError("Learning reference commits or formats differ from pinned sources")
    primary = identities["expansion"]
    _checked(ROOT / primary["path"], primary["sha256"])
    for source in identities["translations"]["files"]:
        _checked(IDENTITIES_PATH.parent / source["path"], source["sha256"])
    sv_path = "tools/learnset_helpers/porymoves_files/sv.json"
    sv = json.loads(_checked(ROOT / "references/ue56-upstream" / sv_path,
                             learnsets["source_sha256"][sv_path]))
    for row in learnsets["species"]:
        if row["sv"] != sv.get(row["sv_json_key"]):
            raise RomError(f"Derived learning data differ from pinned SV source: {row['key']}")
    moves = {row["source_symbol"]: row for row in identities["moves"]}
    legacy = json.loads(_checked(LEGACY_PATH, LEGACY_SHA256))
    if (legacy.get("format") != "ue56-historical-move-aliases-1"
            or legacy["source"]["commit"] != LEGACY_COMMIT
            or legacy["identity_commit"] != COMMIT):
        raise RomError("Historical move identity commits or format differ")
    historical = _checked(LEGACY_PATH.parent / legacy["source"]["path"], legacy["source"]["sha256"])
    english, chinese = {}, {}
    for row in csv.DictReader(io.StringIO(historical.decode("utf-8"))):
        if row["local_language_id"] == "9":
            english.setdefault(row["name"].casefold(), []).append(row["move_id"])
        elif row["local_language_id"] == "12":
            chinese[row["move_id"]] = row["name"]
    for alias in legacy["aliases"]:
        identity = moves[alias["source_symbol"]]
        names = sorted({chinese[value] for value in english.get(identity["english_name"].casefold(), [])
                        if value in chinese})
        if (alias["english_name"] != identity["english_name"]
                or alias["current_names_zh"] != identity["names_zh"]
                or alias["legacy_names_zh"] != names):
            raise RomError("Historical move identity differs from its pinned English-name join")
        identity["names_zh_legacy"] = names
    return (moves,
            {row["source_symbol"]: row for row in learnsets["species"]})


def _resolve(project, symbols, actual_moves, identities):
    actual_moves = {} if actual_moves is None else actual_moves
    if not isinstance(actual_moves, dict) or set(actual_moves) - set(identities):
        raise RomError("Actual move mapping must use known upstream MOVE_* symbols")
    catalog = project.adapter.records("moves")
    native = {}
    for record in catalog:
        if 0 < record["id"] < 938:
            native.setdefault(record["name"].strip(), []).append(record["id"])
    records = {row["id"]: row for row in catalog}
    resolved, entries = {}, []
    for symbol in sorted(symbols):
        identity = identities.get(symbol)
        entry = {"source_symbol": symbol, "status": "refused", "reason": "",
                 "english_name": identity.get("english_name") if identity else None,
                 "names_zh": identity.get("names_zh", []) if identity else [],
                 "legacy_names_zh": identity.get("names_zh_legacy", []) if identity else []}
        allowed_names = {name.strip() for name in entry["names_zh"] + entry["legacy_names_zh"]}
        if identity is None or not identity["names_zh"]:
            entry["reason"] = "No pinned English-to-Simplified-Chinese identity"
        elif symbol in actual_moves:
            target = actual_moves[symbol]
            if type(target) is not int or target not in records or target == 0:
                entry["reason"] = "Caller move ID is not an existing current ROM record"
            elif records[target]["name"].strip() not in allowed_names:
                entry["reason"] = "Caller move ID name does not match its pinned Chinese identity"
            else:
                entry.update(status="resolved", target_id=target, rom_name=records[target]["name"],
                             evidence="caller supplied actual ID; current name exactly matches pinned identity")
        else:
            candidates = sorted({target for name in allowed_names for target in native.get(name, [])})
            if len(candidates) == 1:
                target = candidates[0]
                entry.update(status="resolved", target_id=target, rom_name=records[target]["name"],
                             evidence="unique pinned current or historical Chinese name after outer-whitespace normalization in this ROM's original move table")
            elif candidates:
                entry.update(candidates=candidates,
                             reason="Ambiguous current ROM names; supply the verified actual move ID")
            else:
                entry["reason"] = "No exact native name; new moves require caller-supplied actual IDs"
        if entry["status"] == "resolved":
            name = entry["rom_name"]
            entry["name_match"] = ("current" if name.strip() in entry["names_zh"] else "historical")
            entry["outer_whitespace_removed"] = name != name.strip()
            resolved[symbol] = entry["target_id"]
        entries.append(entry)
    return {"resolved": resolved, "entries": entries,
            "refused": [entry for entry in entries if entry["status"] != "resolved"],
            "source_commit": COMMIT, "translation_commit": TRANSLATION_COMMIT,
            "historical_translation_commit": LEGACY_COMMIT,
            "normalization": "Remove outer whitespace only; preserve every internal character."}


def resolve_moves(project, symbols, actual_moves=None):
    """Translation IDs are provenance only; return IDs read from this current ROM."""
    identities, _ = _references()
    if not isinstance(symbols, (list, tuple, set)) or any(not isinstance(x, str) for x in symbols):
        raise RomError("Move resolution requires a collection of upstream symbols")
    return _resolve(project, symbols, actual_moves, identities)


def _symbols(row):
    sv = row["sv"]
    return ({move["Move"] for move in sv["LevelMoves"]}
            | set(sv["EggMoves"] + sv["TMMoves"] + sv["TutorMoves"] + sv["PreEvoMoves"]))


def _egg_payload(lists):
    words = [word for species in sorted(lists) for word in [20000 + species, *lists[species]]]
    words.append(65535)
    return struct.pack(f"<{len(words)}H", *words)


def _prepare(project, species_map, actual_moves):
    if (not isinstance(species_map, dict) or not species_map
            or any(type(target) is not int for target in species_map.values())
            or len(set(species_map.values())) != len(species_map)):
        raise RomError("Learning import requires unique integer target IDs keyed by source species symbol")
    identities, source_species = _references()
    wanted = [source_species[symbol] for symbol in species_map if symbol in source_species]
    symbols = set().union(*(_symbols(row) for row in wanted)) if wanted else set()
    mapping = _resolve(project, symbols, actual_moves, identities)
    failures = {row["source_symbol"]: row for row in mapping["refused"]}
    resolved = mapping["resolved"]
    adapter, rom = project.adapter, project.rom
    slots = {kind: [row["move"] for row in adapter.records(kind + "_moves")]
             for kind in ("tm", "tutor")}
    prepared, refused = [], []
    lists = {key: value.copy() for key, value in adapter._egg_lists().items()}
    original_lists = {key: value.copy() for key, value in lists.items()}
    for symbol, target in species_map.items():
        try:
            if target < 1200:
                raise RomError("Learning import requires a newly allocated species ID")
            adapter.get_record("species", target)
            row = source_species.get(symbol)
            if row is None:
                raise RomError("No pinned SV learning record for source species symbol")
            missing = [failures[move] for move in sorted(_symbols(row)) if move in failures]
            if missing:
                refused.append({"source_symbol": symbol, "target_id": target,
                                "reason": "Source moves are missing or ambiguous", "missing_moves": missing})
                continue
            sv = row["sv"]
            levels = [{"move": resolved[move["Move"]], "level": move["Level"]}
                      for move in sv["LevelMoves"]]
            eggs = [resolved[move] for move in sv["EggMoves"]]
            teachable = set(sv["TMMoves"] + sv["TutorMoves"])
            teachable_ids = {resolved[move] for move in teachable}
            fields = {"level_up": {"moves": levels}, "egg": {"moves": eggs}}
            raw = {"level_up": b"".join(struct.pack("<HB", item["move"], item["level"])
                                        for item in levels) + b"\0\0\xff"}
            for kind in ("tm", "tutor"):
                compatible = [move in teachable_ids for move in slots[kind]]
                fields[kind] = {"compatible": compatible}
                old = int.from_bytes(rom.read(adapter.species_offset(kind) + target * 16, 16), "little")
                mask = (1 << len(compatible)) - 1
                bits = (old & ~mask) | sum(int(value) << index for index, value in enumerate(compatible))
                raw[kind] = bits.to_bytes(16, "little")
            for kind, values in fields.items():
                adapter._validate_fields(kind, target, values)
            if eggs:
                lists[target] = eggs
            else:
                lists.pop(target, None)
            all_slots = set(slots["tm"] + slots["tutor"])
            prepared.append({"source_symbol": symbol, "key": row["key"], "target_id": target,
                             "fields": fields, "raw": raw,
                             "unrepresented_teachable": [{"source_symbol": move, "target_id": resolved[move]}
                                  for move in sorted(teachable) if resolved[move] not in all_slots],
                             "pre_evolution_moves": [{"source_symbol": move, "target_id": resolved[move]}
                                  for move in sv["PreEvoMoves"]]})
        except (RomError, KeyError, struct.error) as error:
            refused.append({"source_symbol": symbol, "target_id": target, "reason": str(error)})
    egg_payload = _egg_payload(lists)
    manager = getattr(project, "egg_expansion", None)
    maximum = MAX_PAYLOAD_WORDS if manager else adapter.egg_word_count
    if len(egg_payload) // 2 > maximum:
        refused.append({"source_symbol": "egg_table", "reason": "Combined egg table exceeds verified native capacity",
                        "words": len(egg_payload) // 2, "maximum": maximum})
    if manager:
        try:
            _validate_payload(egg_payload, *manager._counts())
            if manager.validate():
                raise RomError(manager.validate()[0]["message"])
        except RomError as error:
            refused.append({"source_symbol": "egg_table", "reason": str(error)})
    report = {"format": "ue56-learning-plan-1", "applied": False, "mapping": mapping,
              "ready": [{key: value for key, value in row.items() if key != "raw"} for row in prepared],
              "refused": refused, "egg_table_words": len(egg_payload) // 2, "egg_table_maximum": maximum,
              "teaching_policy": "Intersect pinned SV TM+Tutor moves with current UE55 TM/Tutor slots; no level/egg-only move grants teaching compatibility.",
              "pre_evolution_policy": "Reported as source evidence; no invented level-0/level-1 rows are inserted."}
    return prepared, egg_payload, lists != original_lists, report


def plan_learnsets(project, species_map, actual_moves=None):
    """Read-only preflight: unresolved moves refuse their species without truncation."""
    return _prepare(project, species_map, actual_moves)[3]


def import_learnsets(project, species_map, actual_moves=None):
    """Write only a wholly resolved batch, with native byte-level readback and rollback."""
    prepared, egg_payload, egg_changed, report = _prepare(project, species_map, actual_moves)
    if report["refused"]:
        raise RomError("Learning batch refused without writes: " + "; ".join(
            f"{row['source_symbol']}: {row['reason']}" for row in report["refused"]))
    adapter, rom = project.adapter, project.rom
    with rom.transaction("Import pinned SV species learning tables"):
        for row in prepared:
            for kind, fields in row["fields"].items():
                adapter.update_record(kind, row["target_id"], fields)
        for row in prepared:
            target = row["target_id"]
            level_at = adapter.species_offset("level_up") + target * 4
            if rom.read(rom.pointer(level_at), len(row["raw"]["level_up"])) != row["raw"]["level_up"]:
                raise RomError(f"Level-up bytes differ after import: {row['source_symbol']}")
            for kind in ("tm", "tutor"):
                if rom.read(adapter.species_offset(kind) + target * 16, 16) != row["raw"][kind]:
                    raise RomError(f"{kind} bytes differ after import: {row['source_symbol']}")
            if adapter.get_record("egg", target)["moves"] != row["fields"]["egg"]["moves"]:
                raise RomError(f"Egg moves differ after import: {row['source_symbol']}")
        if egg_changed and _egg_payload(adapter._egg_lists()) != egg_payload:
            raise RomError("Combined logical egg table bytes differ after import")
        if (egg_changed and not getattr(project.egg_expansion, "split_active", False)
                and rom.read(adapter.egg_offset, len(egg_payload)) != egg_payload):
            raise RomError("Contiguous egg table bytes differ after import")
        if project.egg_expansion and project.egg_expansion.validate():
            raise RomError(project.egg_expansion.validate()[0]["message"])
    report["applied"] = True
    return report


def _egg_state(project):
    """Exact legacy/split payload and pointer snapshot for partial imports."""
    adapter, rom = project.adapter, project.rom
    spans = [(adapter.egg_offset, adapter.egg_word_count * 2)]
    manager = getattr(project, "egg_expansion", None)
    split = manager.split_layout() if manager and getattr(manager, "split_active", False) else None
    if split:
        spans.append((split["table"], split["words"] * 2))
        code_end = next(b for a, b in rom.allocations if a == split["code"])
        spans.append((split["code"], code_end - split["code"]))
    return {"logical_payload": _egg_payload(adapter._egg_lists()), "split_layout": split,
            "native_pointer_bytes": [(at, rom.read(at, 4)) for at in EGG_POINTERS],
            "native_payload_bytes": [(at, rom.read(at, size)) for at, size in spans]}


def import_level_teaching(project, species_map, actual_moves=None):
    """Import complete level lists and represented teaching slots; retain all eggs."""
    prepared, _, _, report = _prepare(project, species_map, actual_moves)
    if report["refused"]:
        raise RomError("Level/teaching batch refused without writes: " + "; ".join(
            f"{row['source_symbol']}: {row['reason']}" for row in report["refused"]))
    adapter, rom = project.adapter, project.rom
    egg_before = _egg_state(project)
    with rom.transaction("Import pinned SV levels and represented teaching slots; preserve egg table"):
        for row in prepared:
            for kind in ("level_up", "tm", "tutor"):
                adapter.update_record(kind, row["target_id"], row["fields"][kind])
        for row in prepared:
            target = row["target_id"]
            at = rom.pointer(adapter.species_offset("level_up") + target * 4)
            if rom.read(at, len(row["raw"]["level_up"])) != row["raw"]["level_up"]:
                raise RomError("Level-up bytes differ after partial import: " + row["source_symbol"])
            for kind in ("tm", "tutor"):
                if rom.read(adapter.species_offset(kind) + target * 16, 16) != row["raw"][kind]:
                    raise RomError(kind + " bytes differ after partial import: " + row["source_symbol"])
        if _egg_state(project) != egg_before:
            raise RomError("Partial learning import changed existing egg pointers, payload or reader state")
    report.update(format="ue56-level-teaching-import-1", applied=True,
                  applied_tables=["level_up", "tm", "tutor"], egg_imported=False,
                  existing_egg_state_byte_identical=True,
                  pending_egg_species=[{"source_symbol": row["source_symbol"], "target_id": row["target_id"],
                                        "moves": row["fields"]["egg"]["moves"]}
                                       for row in prepared if row["fields"]["egg"]["moves"]])
    return report
