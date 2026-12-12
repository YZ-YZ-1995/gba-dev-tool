"""Preview and apply a content blueprint to the editor's live project."""

import json
from functools import cache
from pathlib import Path
from queue import Empty, SimpleQueue
import re
from threading import Thread
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText

from . import content_config
from .adapters import UltimateEmerald55Adapter
from .gui import FIELD_LABELS, TABLE_LABELS
from .gui_choices import identifier_label, record_name
from .gui_evolutions import PARAMETER_NAMES, PARAMETER_REFERENCES
from .gui_stats import ROW_DEFINITIONS
from .rom import RomError


_TABLES = {"move": "moves", "item": "items", "ability": "abilities", "species": "species"}
_SECTIONS = {"move": "招式", "item": "道具", "ability": "特性", "species": "宝可梦"}
_LABELS = FIELD_LABELS | TABLE_LABELS | {
    "format": "报告格式", "source_sha256": "基准 ROM 校验指纹", "working_sha256": "工作 ROM 校验指纹",
    "new_ids": "扩展条目位置", "status": "状态", "sections": "修改类型", "actions": "预定修改",
    "estimated_allocation_bytes": "预计分配字节数", "requires_approved_arena": "需要已授权的空间",
    "errors": "阻止应用的问题", "warnings": "提示", "limitations": "验证范围",
    "applied": "已应用的类型", "transaction": "修改事务", "validation_errors": "校验错误",
    "already_active": "条目已经启用", "fields": "编辑字段", "carriers": "野生携带者", "direct": "基础资料",
    "related": "关联资料", "template": "继承模板", "absorb_type": "吸收属性", "acquisition": "获取途径",
    "wild_carriers": "野生携带者", "egg_moves": "蛋招式", "method": "进化条件", "qualifier": "条件标记",
    "parameter": "条件参数", "auxiliary": "附加参数", "level": "等级", "slots": "携带道具",
    "active": "条目已启用", "record": "条目", "checks": "核对项目", "name": "名称", "description": "说明",
    "summary": "验证统计", "total": "总数", "passed": "通过", "failed": "差异", "skipped": "跳过",
    "expected": "期望值", "actual": "实际值", "evidence": "核对依据", "emulator_verified": "已验证模拟器运行",
    "presence": "启用状态", "project": "工程",
    "native_effect_template": "招式效果模板", "effect_from_template": "模板效果编号",
    "chance_from_template": "模板追加效果概率", "target_from_template": "模板目标",
    "template_is_unique": "模板可唯一识别", "machine_code_matches": "特性代码一致",
    "hold_effect_native_template": "携带效果", "icon_table_relocated": "图标表已迁移",
    "table_count": "表内条目数", "base_backup_fingerprint": "基准副本校验指纹",
    "cross_table_id_ranges": "条目引用在原生表范围内", "enable": "设为可学", "disable": "设为未开放",
}
_STATES = {"ready": "可应用", "blocked": "有阻止应用的问题", "pass": "通过", "fail": "存在差异", "skipped": "跳过"}
_MESSAGE_TEXT = {
    content_config.LIMITATIONS[0]: "验证覆盖 ROM 数据和原生子程序。模拟器与实机上的战斗、进化、商店和存档行为待验证。",
    content_config.LIMITATIONS[1]: "新增宝可梦复用全国图鉴第 1 号及原有的叫声、精灵图和图标。",
    content_config.LIMITATIONS[2]: "首个扩展编号见上方。容量扩展受已核实的原生上限限制，额外特性编号没有对战效果。",
    content_config.LIMITATIONS[3]: "分配空间必须经过核实。连续的 FF 字节需要核实后才能授权。",
    content_config.LIMITATIONS[4]: "商店库存、脚本赠送、捡拾和训练家携带道具暂无已验证的写入方式。",
    content_config.LIMITATIONS[5]: "招式沿用模板的效果、概率和目标。",
    "Exact allocation size also depends on text lengths, level-up copy-on-write and egg-table growth.":
        "实际所需空间还取决于文本长度、升级表独立副本和蛋招式表的增长。",
}


def _preview(report, blueprint, adapter, *, planned):
    ue55 = getattr(adapter, "id", None) == UltimateEmerald55Adapter.id

    @cache
    def record(table, identifier):
        if adapter is None:
            return {}
        try:
            return adapter.get_record(table, identifier)
        except (RomError, KeyError):
            return {}

    def reference(section, identifier, pending):
        if type(identifier) is not int:
            return identifier
        proposal = blueprint.get(section, {}).get("name") if pending and identifier == content_config.NEW_IDS[section] else None
        if isinstance(proposal, str) and proposal.strip():
            return f"{proposal.strip()} [ID {identifier}]"
        table = _TABLES[section]
        result = record(table, identifier)
        if not isinstance(result, dict):
            result = {}
        display = record_name(table, result, ue55=ue55, fallback="未识别" + _SECTIONS[section])
        return f"{display} [ID {identifier}]"

    def slot_label(directory, slot, pending):
        if type(slot) is not int:
            return slot
        native = record(directory, slot).get("move")
        changed = blueprint.get("species", {}).get(directory)
        move = changed.get(str(slot), native) if pending and isinstance(changed, dict) else native
        title = f"槽位 {slot}"
        return f"{title} · {reference('move', move, pending)}" if type(move) is int else title

    def field_value(section, key, value, pending, row=None):
        if isinstance(value, str):
            if key == "effect" and section == "ability" and value == "earth_eater":
                return "土食（earth_eater）"
            if key == "record" and value == "not active":
                return "未启用"
            return _MESSAGE_TEXT.get(value, value) if key in {"warnings", "limitations"} else value
        if key in {"tm_moves", "tutor_moves"} and isinstance(value, dict):
            return {f"槽位 {slot}": reference("move", move, pending) for slot, move in value.items()}
        if key in {"tm", "tutor"}:
            if isinstance(value, list) and all(type(entry) is bool for entry in value):
                return {"可学": [slot_label(f"{key}_moves", slot, pending) for slot, enabled in enumerate(value) if enabled]}
            if isinstance(value, dict) and all(isinstance(slots, list) for slots in value.values()):
                return {_LABELS.get(group, group): [slot_label(f"{key}_moves", slot, pending) for slot in slots]
                        for group, slots in value.items()}
        if key == "stats" and isinstance(value, list) and len(value) == len(ROW_DEFINITIONS):
            return {name: value[index] for index, name, _ in ROW_DEFINITIONS}
        if isinstance(value, list):
            return [field_value(section, key, entry, pending) for entry in value]
        if isinstance(value, dict):
            return {label(section, child, key, value): field_value(section, child, entry, pending, value)
                    for child, entry in value.items()}
        if type(value) is bool:
            return "是" if value else "否"
        if type(value) is not int:
            return value
        if key in {"template", "native_effect_template"} and section in {"move", "item"}:
            return reference(section, value, False)
        if key == "parameter" and row is not None and type(row.get("method")) is int:
            method = row["method"]
            kind = PARAMETER_REFERENCES.get(method)
            target = {"道具": "item", "招式": "move", "队伍宝可梦": "species"}.get(kind)
            if target is not None:
                return reference(target, value, pending)
            if kind == "招式属性":
                return field_value("move", "type", value, pending)
            if method in PARAMETER_NAMES:
                return f"{PARAMETER_NAMES[method]} {value}"
        if key in {"hold_effect", "hold_effect_native_template"} and value in (0, 24):
            return f"{'无携带效果' if value == 0 else '努力值加成'} [ID {value}]"
        if key == "target" and row is not None and "method" in row:
            return reference("species", value, pending)
        references = {"species": "species", "items": "item", "slots": "item", "abilities": "ability",
                      "move": "move", "egg_moves": "move"}
        if key in references or key.startswith(("tm_moves[", "tutor_moves[", "wild_carrier[")):
            target = "item" if key.startswith("wild_carrier[") else references.get(key, "move")
            return reference(target, value, pending)
        choices = {
            "type": ("moves", "type"), "absorb_type": ("moves", "type"), "types": ("species", "types"),
            "growth": ("species", "growth"), "egg_groups": ("species", "egg_groups"),
            "gender_ratio": ("species", "gender_ratio"), "category": ("moves", "category"),
            "target": ("moves", "target"), "target_from_template": ("moves", "target"),
            "method": ("evolutions", "method"),
        }
        if key in choices:
            if key == "method" and value == 0:
                return "空槽 [ID 0]"
            name = identifier_label(*choices[key], value)
            return name if "[ID " in name else f"{name} [ID {value}]"
        return value

    def label(section, key, parent="", row=None):
        if key == "species" and row is not None and "slots" in row:
            return "携带宝可梦"
        if key == "target" and row is not None and "method" in row:
            return "进化目标"
        if key == "effect" and section == "ability":
            return "特性效果"
        if parent == "fields":
            return _LABELS.get(key, key)
        return _SECTIONS.get(key, _LABELS.get(key, key))

    def check_label(section, key):
        if key.endswith(".active") and key[:-7] in _SECTIONS:
            return f"{_SECTIONS[key[:-7]]}已启用"
        match = re.fullmatch(r"(tm_moves|tutor_moves|wild_carrier)\[(\d+)\]", key)
        if match:
            directory, index = match[1], int(match[2])
            if directory == "wild_carrier":
                return f"野生携带 · {reference('species', index, False)}"
            return f"{_LABELS[directory]} · 槽位 {index}"
        return label(section, key)

    view = {}
    for key, value in report.items():
        if key == "new_ids":
            value = {_SECTIONS[section]: reference(section, identifier, planned) for section, identifier in value.items()}
        elif key in {"sections", "applied"}:
            value = [_SECTIONS.get(section, section) for section in value]
        elif key == "status":
            value = _STATES.get(value, value)
        elif key == "checks":
            rows = []
            for entry in value:
                section, field = entry["category"], entry["name"]
                values = {_LABELS[k]: field_value(section, field, entry[k], k == "expected")
                          for k in ("expected", "actual") if k in entry}
                rows.append({"类别": label(section, section), "核对项目": check_label(section, field),
                             "状态": _STATES.get(entry["status"], entry["status"]),
                             **values, "核对依据": entry["evidence"]})
            value = rows
        elif key == "actions":
            value = {_SECTIONS[section]: field_value(section, key, fields, planned) for section, fields in value.items()}
        else:
            value = field_value("", key, value, planned)
        view[_LABELS.get(key, key)] = value
    return json.dumps(view, ensure_ascii=False, indent=2)


def show_blueprint(editor, parent=None):
    if editor.project is None or not editor._finish_form():
        return None
    return _BlueprintDialog(editor, parent or editor.root)


class _BlueprintDialog(tk.Toplevel):
    def __init__(self, editor, parent):
        super().__init__(parent)
        self.editor = editor
        self.project = editor.project
        self.reviewed = None
        self.running = False
        self.previous_grab = self.grab_current()
        self.title("内容蓝图")
        self.transient(parent)
        self.geometry("760x500")
        self.minsize(540, 350)
        self.protocol("WM_DELETE_WINDOW", self._close)

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(3, weight=1)
        ttk.Label(body, text=f"当前工程：{editor.directory}").grid(row=0, column=0, columnspan=2, sticky="w")
        self.path = tk.StringVar(master=self)
        ttk.Entry(body, textvariable=self.path, state="readonly").grid(row=1, column=0, sticky="ew", pady=8)
        self.browse = ttk.Button(body, text="选择蓝图…", command=self._browse)
        self.browse.grid(row=1, column=1, padx=(8, 0))
        actions = ttk.Frame(body)
        actions.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.buttons = {
            operation: ttk.Button(actions, text=label, command=lambda key=operation: self._run(key))
            for operation, label in (("plan", "预检"), ("apply", "应用到当前工程"), ("verify", "回读验证"))
        }
        for button in self.buttons.values():
            button.pack(side="left", padx=(0, 6))
        self.output = ScrolledText(body, wrap="word", state="disabled", padx=8, pady=8)
        self.output.grid(row=3, column=0, columnspan=2, sticky="nsew")
        self.status = tk.StringVar(master=self, value="选择蓝图文件（.json）。预检与回读使用当前已应用的工程数据。")
        ttk.Label(body, textvariable=self.status).grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.close_button = ttk.Button(body, text="关闭", command=self._close)
        self.close_button.grid(row=4, column=1, sticky="e", pady=(8, 0))
        self._controls()
        self.grab_set()
        self.browse.focus_set()

    def _controls(self):
        self.browse.configure(state="disabled" if self.running else "normal")
        self.close_button.configure(state="disabled" if self.running else "normal")
        for action, button in self.buttons.items():
            available = self.path.get() and not self.running and (action != "apply" or self.reviewed is not None)
            button.configure(state="normal" if available else "disabled")

    def _show(self, status, text=""):
        self.status.set(status)
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)
        self.output.configure(state="disabled")

    def _browse(self):
        path = filedialog.askopenfilename(parent=self, title="选择内容蓝图",
                                          initialdir=str(self.editor.directory), filetypes=[("内容蓝图", "*.json")])
        if path:
            self.path.set(path)
            self.reviewed = None
            self._show("蓝图已选定，可以预检或回读。")
            self._controls()

    def _run(self, action):
        stamp = self.editor._stamp()
        reviewed = self.reviewed
        if action == "apply" and (reviewed is None or reviewed[0] != stamp):
            self.reviewed = None
            self._show("工程数据已变化，请重新预检。")
            self._controls()
            return

        selected = Path(self.path.get())
        self.running = True
        if action != "verify":
            self.reviewed = None
        self._controls()
        self._show("正在处理蓝图…")
        result = SimpleQueue()

        def run():
            try:
                blueprint = content_config.load_blueprint(path=selected)
                if action == "apply" and blueprint != reviewed[1]:
                    raise ValueError("蓝图文件已变化，请重新预检。")
                operation = getattr(content_config, action)
                result.put((blueprint, operation(self.project, blueprint)))
            except Exception as error:
                result.put(error)

        def check():
            try:
                value = result.get_nowait()
            except Empty:
                self.after(50, check)
                return
            self.running = False
            if isinstance(value, Exception):
                self._show("操作失败", str(value))
            else:
                blueprint, report = value
                if action == "plan":
                    ready = report["status"] == "ready"
                    if ready:
                        self.reviewed = stamp, blueprint
                    status = "预检通过，可以应用。" if ready else "预检未通过，请查看报告中的问题。"
                elif action == "apply":
                    status = "已应用，可在修改器中撤销。保存工程以保留修改。"
                    self.editor.refresh_data()
                    self.editor.status.set(status)
                else:
                    status = "回读验证通过。" if report["status"] == "pass" else "回读发现差异，请查看报告。"
                self._show(status, _preview(report, blueprint, self.project.adapter, planned=action == "plan"))
            self._controls()

        Thread(target=run, daemon=True).start()
        self.after(50, check)

    def _close(self):
        if self.running:
            return
        self.destroy()
        if self.previous_grab is not None and self.previous_grab.winfo_exists():
            self.previous_grab.grab_set()
