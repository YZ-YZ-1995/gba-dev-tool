"""Read-only reference tables for the five native move and item fields."""

from collections import Counter, defaultdict

from . import gui_choices, gui_labels
from .adapters import MOVE_SCALARS
from .catalogs import ITEM_FIELDS
from .native_item_help import hold_parameter_templates, item_use_details
from .rom import GBA_BASE, RomError


ENGINE_TABLES = {
    "engine_move_effects": "引擎效果编号",
    "engine_move_flags": "招式特性标志",
    "engine_hold_effects": "携带效果编号",
    "engine_hold_parameters": "携带效果参数",
    "engine_item_types": "引擎用途编码",
}
_EFFECT_FIELDS = {
    "engine_move_effects": ("moves", "effect"),
    "engine_hold_effects": ("items", "hold_effect"),
}
_USE_TITLES = {
    0: "邮件、占位或大师球类型", 1: "队伍使用或高级球类型", 2: "场景使用或超级球类型",
    3: "专用菜单或精灵球类型", 4: "背包处理或狩猎球类型",
}
_NATIVE_FIELDS = {"moves": {name: offset for name, offset, _ in MOVE_SCALARS},
                  "items": {name: values[0] for name, values in ITEM_FIELDS.items()}}
_EFFECT_LOOKUP = 0x1D5CD80
_EFFECT_LOOKUP_CODE = bytes.fromhex("0c20398841430a4a8a5c0a4b9200d058")
_EFFECT_ROOT = 0x1D5CDB4
_EFFECT_TABLE = 0x1D04548
_EFFECT_COUNT = 220
_EXAMPLE_LIMIT = 5
_USAGE_EXAMPLES = {
    (1, 1): (13, 34, 68), (1, 2): (2, 289, 290, 293), (1, 5): (804, 54, 55),
    (2, 1): (85, 617), (2, 5): (259, 262, 261), (4, 1): (83, 187, 46), (4, 5): (182, 120, 119),
}


def _field(key, label, group, value):
    return {"key": key, "label": label, "group": group, "value": value, "multiline": "\n" in value}


def _name(table, row):
    if not row.get("id"):
        return ""
    name = gui_choices.record_name(table, row, ue55=True, fallback="")
    return "" if name in ("预留道具槽", "背包箭头（占位）") else name


def _sample(table, row):
    return f"{_name(table, row)}（编号 {row['id']}）"


def _examples(table, rows, preferred=()):
    by_name = {}
    if preferred:
        indexed = {row["id"]: row for row in rows}
        rows = (*(indexed[identifier] for identifier in preferred if identifier in indexed), *rows)
    for row in rows:
        if name := _name(table, row):
            by_name.setdefault(name, row)
            if len(by_name) == _EXAMPLE_LIMIT:
                break
    return tuple(by_name.values())


def move_effect_script_slot(rom, identifier):
    if not 0 <= identifier < _EFFECT_COUNT:
        return None
    try:
        if (rom.read(_EFFECT_LOOKUP, len(_EFFECT_LOOKUP_CODE)) == _EFFECT_LOOKUP_CODE
                and rom.pointer(_EFFECT_ROOT) == _EFFECT_TABLE):
            cell = _EFFECT_TABLE + identifier * 4
            return cell, rom.pointer(cell)
    except RomError:
        pass
    return None


class EngineReference:
    """Build each reference once for the current working-project revision."""

    def __init__(self, index, *, adapter=None):
        self.index = index
        self.adapter = adapter
        self._details = {}
        self._samples = {}

    def rows(self, table):
        return [{"id": row["id"], "name": row["name"], "detail": row["detail"],
                 "searchText": " ".join(f"{field['label']} {field['value']}" for field in row["fields"])}
                for row in self._table(table).values()]

    def detail(self, table, identifier):
        record = self._table(table)[identifier]
        kind, key, examples, matching = self._samples[table, identifier]
        fields = list(record["fields"])
        if self.adapter is not None and table == "engine_move_effects" and (
                location := move_effect_script_slot(self.adapter.rom, identifier)):
            index, entry = location
            fields.append(_field("dispatch", "共用战斗脚本", "原生读取位置",
                                 f"0x{_EFFECT_LOOKUP:08X} 读取招式效果字节并索引脚本表。\n"
                                 f"指针槽 0x{index:08X} → 脚本入口 0x{entry:08X}（文件偏移）。"
                                 "\n同组招式可在脚本内按招式编号另行分流。"))
        evidence = {}
        if self.adapter is not None:
            for row in examples:
                if value := self._record_evidence(kind, key, row):
                    evidence[row["id"]] = value
                    fields.append(_field(f"evidence_{row['id']}", _sample(kind, row), "原始字段与实际条目", value))
        uses = []
        for row in {row["id"]: row for row in (*examples, *matching)}.values():
            entry = {"table": kind, "id": row["id"], "label": _sample(kind, row)}
            if value := evidence.get(row["id"]):
                entry["evidence"] = value
            if key == "flags":
                entry["observation"] = f"完整字节 0x{row[key]:02X}"
            elif key == "hold_param":
                entry["observation"] = f"参数 {row[key]}"
                if identifier == 0:
                    template = hold_parameter_templates(row)[0]
                    entry["interpretation"] = template.removeprefix("存储值为 {value}。").replace("{value}", str(row[key]))
            elif key == "item_type":
                entry["observation"] = gui_choices.ITEM_POCKET_NAMES.get(row["pocket"], f"背包分类 {row['pocket']}")
            uses.append(entry)
        return {**record, "fields": fields, "engineUses": uses}

    def _table(self, table):
        if table not in self._details:
            label = ENGINE_TABLES[table]
            records = {}
            for identifier, name, summary, meta, fields, kind, key, examples, matching in self._records(table):
                self._samples[table, identifier] = kind, key, examples, matching
                records[identifier] = {
                    "id": identifier, "table": table, "name": name, "detail": summary, "readonly": True,
                    "meta": f"{label} · {meta}", "fields": fields,
                    "links": [{"label": _sample(kind, row), "table": kind, "id": row["id"]} for row in examples],
                }
            self._details[table] = records
        return self._details[table]

    def identifiers(self, table):
        return list(self._table(table))

    def _record_evidence(self, table, key, row):
        adapter = self.adapter
        identifier = row["id"]
        details = []
        descriptor = adapter.tables[table]
        offset = descriptor["offset"] + identifier * descriptor["stride"] + _NATIVE_FIELDS[table][key]
        try:
            record = adapter.get_record(table, identifier)
            value = adapter.rom.read(offset, 1)[0]
            if value == row[key] == record[key]:
                details.append(f"字段文件偏移 0x{offset:08X} · 原值 {value}（0x{value:02X}）")
            if table == "moves":
                scalar = []
                if record.get("power"):
                    scalar.append(f"威力字段 {record['power']}")
                if record.get("chance"):
                    scalar.append(f"追加效果字段 {record['chance']}%")
                if record.get("priority"):
                    scalar.append(f"先制度 {record['priority']:+d}")
                if scalar:
                    details.append(" · ".join(scalar))
            elif key == "item_type":
                start = offset - _NATIVE_FIELDS[table][key]
                for label, column in (("背包使用回调", 28), ("战斗使用回调", 36)):
                    target = int.from_bytes(adapter.rom.read(start + column, 4), "little")
                    if GBA_BASE < target < GBA_BASE + len(adapter.rom.data) and target & 1:
                        details.append(f"{label} 0x{target:08X}（GBA 地址）")
            description = record.get("description", "").replace("{换行}", " ").replace("{切页}", " ")
            description = " ".join(description.split())
            if description:
                details.append(f"条目说明　{description}")
        except (RomError, KeyError):
            pass
        return "\n".join(details)

    def _records(self, table):
        if table in _EFFECT_FIELDS:
            catalog, key = _EFFECT_FIELDS[table]
            groups = defaultdict(list)
            for record in self.index(catalog).values():
                if key in record and _name(catalog, record):
                    groups[record[key]].append(record)
            options = gui_labels.native_field_options(catalog, {"id": None}, key, self.index)
            for identifier, (name, explanation) in sorted(options.items()):
                preferred = (13, 34, 83, 1) if catalog == "items" and identifier == 0 else ()
                examples = _examples(catalog, groups[identifier], preferred)
                explanation = explanation.partition("\n同编号示例")[0]
                count = len(groups[identifier])
                fields = [_field("meaning", "效果含义", "对照说明", explanation)]
                if examples:
                    fields.append(_field("examples", "使用此编号的条目", "当前工程示例",
                                         "\n".join(_sample(catalog, row) for row in examples)))
                yield identifier, name, f"{count} 个条目", f"编号 {identifier}", fields, catalog, key, examples, groups[identifier]
        elif table == "engine_move_flags":
            yield from self._flags()
        elif table == "engine_hold_parameters":
            yield from self._parameters()
        else:
            yield from self._use_types()

    def _flags(self):
        labels = gui_choices.MOVE_FLAGS | {0x80: "含义待核实"}
        details = getattr(gui_choices, "MOVE_FLAG_DETAILS", gui_choices.MOVE_FLAGS)
        moves = [row for row in self.index("moves").values() if _name("moves", row)]
        for mask, label in labels.items():
            hex_mask = f"0x{mask:02X}"
            rule = details.get(mask, "此位的用途尚未确认。")
            matching = [row for row in moves if row.get("flags", 0) & mask]
            examples = _examples("moves", matching)
            fields = [
                _field("meaning", "标志位含义", "对照说明", rule),
                _field("mask", "组合方式", "对照说明", f"本位的十进制值为 {mask}，十六进制为 {hex_mask}。组合多个标志时，将各自的值相加。"),
            ]
            if examples:
                fields.append(_field("examples", "设有此位的招式", "当前工程示例",
                                     "\n".join(f"{_sample('moves', row)} · 完整字节 0x{row['flags']:02X}" for row in examples)))
            yield mask, label, hex_mask, f"十进制 {mask} · {hex_mask} · {len(matching)} 个招式", fields, "moves", "flags", examples, matching

    def _parameters(self):
        items = defaultdict(list)
        for row in self.index("items").values():
            if "hold_effect" in row and "hold_param" in row and _name("items", row):
                items[row["hold_effect"]].append(row)
        options = gui_labels.native_field_options("items", {"id": None}, "hold_effect", self.index)
        common = hold_parameter_templates({})
        for effect, (label, _) in sorted(options.items()):
            rows = items[effect]
            if effect == 0:
                supported = {row["id"]: row for row in rows}
                examples = tuple(supported[item] for item in (13, 19, 34, 42, 83) if item in supported) or _examples("items", rows)
                rule = "无通用携带效果时，参数的解释随道具变化。药品、喷雾等各有自己的使用程序。"
            else:
                examples = _examples("items", sorted(rows, key=lambda row: row["hold_param"] == 0))
                rule = common.get(effect, "该效果的参数用途尚未核实。下方列出本工程存储的值，可进入具体道具查看使用条件。")
                rule = rule.removeprefix("存储值为 {value}。").replace("{value}", "参数值")
            fields = [_field("meaning", "参数含义", "对照说明", rule)]
            if rows:
                counts = Counter(row["hold_param"] for row in rows)
                observed = "、".join(f"{value}（{count} 个）" for value, count in sorted(counts.items()))
                fields.append(_field("values", "当前工程的参数值", "当前工程示例", observed))
            if examples:
                descriptions = []
                for row in examples:
                    raw = str(row["hold_param"])
                    template = hold_parameter_templates(row)[0] if effect == 0 else common.get(effect, "")
                    template = template.removeprefix("存储值为 {value}。")
                    context = template.replace("{value}", raw)
                    descriptions.append(f"{_sample('items', row)} · 参数 {raw}" + (f"。{context}" if context else ""))
                fields.append(_field("examples", "道具与原始参数", "当前工程示例", "\n".join(descriptions)))
            yield effect, label, f"{len(rows)} 个道具", f"携带效果编号 {effect}", fields, "items", "hold_param", examples, rows

    def _use_types(self):
        by_code = defaultdict(lambda: defaultdict(list))
        for row in self.index("items").values():
            if "item_type" in row and "pocket" in row and _name("items", row):
                by_code[row["item_type"]][row["pocket"]].append(row)
        for code in sorted(by_code.keys() | set(range(12))):
            ball = item_use_details(2, code).partition("。")[0]
            label = _USE_TITLES.get(code, ball or "用途待核实")
            fields = [_field("meaning", "如何解释本编码", "对照说明", "该字节和道具的背包分类、使用回调共同决定处理方式。")]
            pockets = by_code[code]
            known = ({2} if ball else set()) | ({0, 1} if code == 0 else set())
            representatives = []
            for pocket in sorted(pockets.keys() | known):
                name = gui_choices.ITEM_POCKET_NAMES.get(pocket, f"背包分类 {pocket}")
                rule = item_use_details(pocket, code) or "此编码在该背包分类下的用途尚未确认。"
                summary = rule
                if samples := _examples("items", pockets[pocket], _USAGE_EXAMPLES.get((code, pocket), ())):
                    rule += "\n当前工程示例  " + "、".join(_sample("items", row) for row in samples)
                    representatives.append(samples[0])
                fields.append({**_field(f"pocket_{pocket}", name, "各背包分类的含义", rule), "summary": summary})
            matching = [row for group in pockets.values() for row in group]
            yield code, label, "按背包分类", f"用途编码 {code}", fields, "items", "item_type", tuple(representatives), matching
