"""Chinese names and field groups shared by the desktop and browser editors."""

from .adapters import UltimateEmerald55Adapter
from .gui_choices import HOLD_EFFECT_NAMES, MOVE_EFFECT_DETAILS, MOVE_EFFECT_NAMES, field_explanation, options_for, record_name
from .native_item_help import HOLD_EFFECT_DETAILS, hold_parameter_templates, item_use_details

TABLE_LABELS = {
    "species": "宝可梦", "moves": "招式", "evolutions": "进化条件",
    "level_up": "升级招式", "tm": "学习器招式", "tutor": "教学招式", "egg": "蛋招式",
    "tm_moves": "全局学习器目录", "tutor_moves": "全局教学目录",
    "dex": "全国图鉴",
    "abilities": "特性", "items": "道具",
}


def ordered_tables(tables):
    first = ("species", "abilities", "moves", "items")
    return [table for table in first if table in tables] + [table for table in tables if table not in first]


FIELD_LABELS = {
    "name": "名称", "stats": "种族值",
    "types": "属性", "catch_rate": "捕获率", "exp_yield": "基础经验值",
    "ev_yield": "击倒所得努力值", "items": "携带道具", "gender_ratio": "性别比例",
    "egg_cycles": "孵化周期", "friendship": "初始亲密度", "growth": "成长曲线",
    "egg_groups": "蛋组", "abilities": "特性", "effect": "引擎效果编号",
    "power": "威力", "type": "属性", "accuracy": "命中率", "pp": "PP",
    "chance": "追加效果概率", "target": "目标", "priority": "优先度",
    "flags": "招式特性标志", "category": "分类", "evolutions": "进化条件",
    "move": "目录招式", "moves": "招式列表", "compatible": "可学习标记",
    "height": "身高（单位 0.1 米）", "weight": "体重（单位 0.1 千克）", "description": "图鉴描述",
    "price": "价格", "hold_effect": "携带效果编号", "hold_param": "携带效果参数",
    "pocket": "背包分类", "item_type": "引擎用途编码", "hp": "体力", "attack": "攻击",
}
FIELD_GROUPS = {
    "species": (
        ("基本资料", ("name", "types")),
        ("种族值", ("stats",)),
        ("特性与携带", ("abilities", "items")),
        ("培养与孵化", ("growth", "egg_groups", "gender_ratio", "egg_cycles", "friendship",
                     "catch_rate", "exp_yield", "ev_yield")),
    ),
    "moves": (
        ("基本资料", ("name", "type", "category", "description")),
        ("战斗数值", ("power", "accuracy", "pp", "priority", "chance", "target")),
        ("引擎字段", ("effect", "flags")),
    ),
    "items": (
        ("基本资料", ("name", "description", "price", "pocket")),
        ("引擎字段", ("hold_effect", "hold_param", "item_type")),
    ),
}
LEARNING_TABLES = ("level_up", "egg", "tm", "tutor")
SPECIES_TABLES = ("species", "evolutions", *LEARNING_TABLES)
MOVE_CATALOGS = ("tm_moves", "tutor_moves")
FIELD_SLOTS = {
    "abilities": ("普通特性 1", "普通特性 2", "隐藏特性"),
    "items": ("携带道具 1", "携带道具 2"),
}
STAT_NAMES = ("体力", "攻击", "防御", "速度", "特攻", "特防")
PARAMETER_REFERENCES = {
    6: "道具", 7: "道具", 16: "招式", 20: "道具", 21: "道具", 25: "队伍宝可梦",
    27: "道具", 28: "道具", 29: "招式属性", 0xFB: "道具", 0xFC: "招式", 0xFD: "道具",
}
PARAMETER_NAMES = {method: "等级" for method in (4, 8, 9, 10, 11, 12, 13, 14, 18, 19, 22, 23, 24, 26, 30, 32, 33)}
PARAMETER_NAMES.update(PARAMETER_REFERENCES | {15: "美丽度（记录值）", 17: "地点编号", 0xFF: "恢复标记"})


def evolution_labels(rows, species_id, methods=None):
    from . import native_basculin_evolution as basculin, native_bisharp_evolution as bisharp

    if methods is None:
        methods = options_for("evolutions", "method", [row["method"] for row in rows])
    parameter_kinds = PARAMETER_REFERENCES
    if species_id == bisharp.SPECIES and bisharp.ROW in rows:
        parameter_kinds = parameter_kinds | {bisharp.METHOD: "道具"}
        methods = {label: value for label, value in methods.items() if value != bisharp.METHOD}
        methods[f"击倒携带道具的同类 {bisharp.REQUIRED_KOS} 次后升级 [编号 {bisharp.METHOD}]"] = bisharp.METHOD
    if species_id == basculin.SPECIES and any(
        tuple(row[key] for key in basculin.FIELDS) in basculin.NEW_ROWS for row in rows
    ):
        methods = {label: value for label, value in methods.items() if value != basculin.METHOD}
        methods[f"累计受反作用力伤害 {basculin.DAMAGE_REQUIRED} 点后升级 [编号 {basculin.METHOD}]"] = basculin.METHOD
    return methods, parameter_kinds


def index_records(project, table):
    adapter = project.adapter
    records = getattr(adapter, "record_index", None) or adapter.records
    indexed = {record["id"]: record for record in records(table)}
    if table == "items" and getattr(adapter, "id", None) == UltimateEmerald55Adapter.id:
        from .native_next102_items import SHOP_ALIASES, is_retired_row

        descriptor = adapter.tables[table]
        for identifier in indexed.keys() & SHOP_ALIASES.keys():
            at = descriptor["offset"] + identifier * descriptor["stride"]
            if is_retired_row(project.rom, identifier, at):
                del indexed[identifier]
    return indexed


def field_label(table, record, key, value, *, ue55=False):
    if key == "name" and record_name(table, record, ue55=ue55) != value.strip():
        return "名称（ROM 原文）"
    if key == "description" and table in ("abilities", "items", "moves"):
        return "效果说明"
    if key == "category" and table == "dex":
        return "分类名称"
    return FIELD_LABELS.get(key, key)


def native_field_options(table, record, key, index):
    """Pair engine bytes with verified behavior and examples from the open ROM."""
    groups = {}
    pocket = record.get("pocket")
    for identifier, example in index(table).items():
        if key not in example or (key == "item_type" and example.get("pocket") != pocket):
            continue
        samples = groups.setdefault(example[key], [])
        if not identifier or len(samples) == 4:
            continue
        name = record_name(table, example, ue55=True, fallback="")
        if name and name not in ("预留道具槽", "背包箭头（占位）"):
            samples.append((name, identifier))

    if key == "item_type":
        details = {value: item_use_details(pocket, value) for value in groups}
        known = {value: meaning.split("。", 1)[0] for value, meaning in details.items() if meaning}
    elif key == "hold_effect":
        details = HOLD_EFFECT_DETAILS
        known = {**HOLD_EFFECT_DETAILS, **HOLD_EFFECT_NAMES}
    else:
        details = MOVE_EFFECT_NAMES | MOVE_EFFECT_DETAILS
        known = MOVE_EFFECT_NAMES
    choices = {}
    for value in sorted(groups.keys() | details.keys()):
        samples = groups.get(value, [])
        title = known.get(value) or (f"{samples[0][0]}同组" if samples else "用途尚未核实")
        meaning = details.get(value) or "当前仅核实了记录中的编号，尚无通用行为说明。"
        if samples:
            examples = "、".join(f"{name} #{identifier}" for name, identifier in samples)
            qualifier = "同背包分类、同编码" if key == "item_type" else "同编号"
            meaning += f"\n{qualifier}示例 · {examples}"
        choices[value] = (title, meaning)
    return choices


def explain_native_field(table, record, key, value, index):
    if key == "hold_param":
        templates = hold_parameter_templates(record)
        return templates.get(record.get("hold_effect"), "参数 {value} 的用途取决于对应的携带效果，目前尚未核实。").replace("{value}", str(value))
    if key in ("effect", "hold_effect", "item_type"):
        choices = native_field_options(table, record, key, index)
        return choices.get(value, ("", "当前工程暂无可核对的用途说明。"))[1]
    return field_explanation(table, key, value)
