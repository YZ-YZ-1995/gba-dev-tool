"""Read native learning tables and describe their rows without importing Tk."""

from dataclasses import dataclass
import struct

from .adapters import EGG_MOVE_LIMIT, UltimateEmerald55Adapter
from .gui_choices import identifier_label, record_name
from .gui_tutor_extensions import read_extensions


SOURCES = {
    "level_up": "升级",
    "egg": "蛋招式",
    "tm": "学习器",
    "tutor": "教学",
    "reminder": "回忆",
    "mirror_herb": "模仿香草",
}
ALL_SOURCES = "全部方式"
BASE_FORM = "默认形态"
ALL_COMPATIBILITIES = "全部状态"
AVAILABLE = "可学"
UNAVAILABLE = "未开放"
CATALOGS = {"tm": "tm_moves", "tutor": "tutor_moves"}
EDITABLE_SOURCES = {"level_up": "升级招式", "egg": "蛋招式"}
FIELDS = {"level_up": "moves", "egg": "moves", "tm": "compatible", "tutor": "compatible"}


@dataclass(frozen=True)
class LearnRow:
    source: str
    slot: int
    move: int
    condition: str
    compatible: bool = True

    @property
    def key(self):
        return f"{self.source}:{self.slot}"


def supported_sources(adapter, species_id):
    if adapter is None or species_id is None or "moves" not in adapter.tables:
        return ()
    return tuple(
        source for source in FIELDS
        if source in adapter.tables
        and species_id < adapter.tables[source].get("count", species_id + 1)
        and (source not in CATALOGS or CATALOGS[source] in adapter.tables)
    )


def move_matches(record, move, query, *, ue55=False):
    query = query.strip().casefold()
    query = query.removeprefix("#").removeprefix("id ").removeprefix("招式编号").removeprefix("编号").strip()
    if query.isdecimal():
        return int(query) == move
    return not query or query in move_label(record, move, ue55=ue55).casefold()


def move_label(record, move, *, numbered=False, ue55=False):
    name = record_name("moves", record, ue55=ue55, fallback="") if record else ""
    if not name:
        name = "未命名招式" if record else "未收录招式"
        numbered = True
    return f"{name}（招式编号 {move}）" if numbered else name


def catalog_slot_label(source, slot, *, ue55=False):
    # UE55 item rows 378–497 follow the TM table and 498–505 are HMs 01–08.
    if source == "tm" and ue55 and 0 <= slot < 128:
        return f"招式学习器 {slot + 1:02d}" if slot < 120 else f"秘传机器 {slot - 119:02d}"
    return f"{SOURCES[source]}目录槽 {slot:02d}"


def learn_rows(draft, catalog, reminders=(), mirror_herb=(), *, ue55=False):
    """Keep duplicate move IDs in separate rows when native slots differ."""
    for slot, row in enumerate(draft.get("level_up", ())):
        level = row["level"]
        condition = "进化时（0）" if ue55 and level == 0 else f"{level} 级"
        yield LearnRow("level_up", slot, row["move"], condition)
    for slot, move in enumerate(draft.get("egg", ())):
        condition = f"第 {slot + 1} 项"
        if slot >= EGG_MOVE_LIMIT:
            condition += "（超限）"
        yield LearnRow("egg", slot, move, condition)
    for source in CATALOGS:
        compatible = draft.get(source, ())
        for slot, move in catalog.get(source, {}).items():
            if move and 0 <= slot < len(compatible):
                yield LearnRow(source, slot, move, catalog_slot_label(source, slot, ue55=ue55), compatible[slot])
    for slot, move in enumerate(reminders):
        yield LearnRow("reminder", slot, move, "扩展回忆")
    for slot, move in enumerate(mirror_herb):
        yield LearnRow("mirror_herb", slot, move, "形态专属")


def _extensions(adapter, cache):
    if cache is not None and "extensions" in cache:
        return cache["extensions"]
    try:
        reminders, forms = read_extensions(adapter)
        result = reminders, forms, ""
    except (OSError, struct.error, ValueError):
        result = {}, {}, "附加教学数据未通过校验。当前显示通用学习表。"
    if cache is not None:
        cache["extensions"] = result
    return result


def learnset_data(adapter, species_id, source=None, *, cache=None):
    """Give the browser ROM values and labels, caching extension proofs within one revision."""
    sources = tuple(kind for kind in supported_sources(adapter, species_id) if source is None or source == kind)
    if not sources:
        return None
    ue55 = getattr(adapter, "id", None) == UltimateEmerald55Adapter.id
    records = getattr(adapter, "record_index", None) or adapter.records
    moves = {}
    for record in records("moves"):
        identifier = record["id"]
        if identifier:
            moves[identifier] = {
                "name": move_label(record, identifier, ue55=ue55),
                "label": move_label(record, identifier, numbered=True, ue55=ue55),
                **{field: identifier_label("moves", field, record[field])
                   for field in ("type", "category") if field in record},
                **{field: record[field] for field in ("power", "accuracy", "pp") if field in record},
            }
    base = {kind: adapter.get_record(kind, species_id)[FIELDS[kind]] for kind in sources}
    catalog = {
        kind: [{"slot": item["id"], "move": item["move"], "label": catalog_slot_label(kind, item["id"], ue55=ue55)}
               for item in records(CATALOGS[kind]) if item["move"] and 0 <= item["id"] < len(base[kind])]
        for kind in sources if kind in CATALOGS
    }
    reminders, forms, notice = _extensions(adapter, cache) if ue55 else ({}, {}, "")

    profiles = []
    for form in forms.get(species_id, ()):
        overrides = {kind: values for kind, values in form.compatibility.items() if kind in sources}
        if "level_up" in sources:
            overrides["level_up"] = [{"move": move, "level": level} for move, level in form.levels]
        if "egg" in sources and form.egg is not None:
            overrides["egg"] = form.egg
        if not overrides and source is not None:
            continue
        profiles.append({"name": form.name, "overrides": overrides,
                         "reminders": form.reminders if source is None else (),
                         "mirror_herb": form.mirror_herb if source is None else ()})

    return {
        "source": source, "sources": SOURCES, "base": base, "catalog": catalog, "moves": moves,
        "fields": {kind: FIELDS[kind] for kind in sources}, "forms": profiles,
        "reminders": reminders.get(species_id, ()) if source is None else (),
        "notice": notice, "ue55": ue55, "editable": species_id not in (0, 412),
        "limits": {"egg": EGG_MOVE_LIMIT, "level_up": 127},
    }
