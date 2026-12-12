"""Run the shared development tools from a project-aware Tk workbench."""

from dataclasses import dataclass
from functools import cache
import json
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .adapters import detect_adapter
from .dev_tools import FIELDS, ROOT, TOOL_LABELS, TOOLS, tool_arguments, tool_command
from .gui_choices import EVOLUTION_METHOD_NAMES, identifier_label, record_name
from .gui_evolutions import PARAMETER_NAMES, PARAMETER_REFERENCES
from .project import _read_journal, atomic_write
from .rom import RomError, RomImage


INPUT_TYPES = {
    "rom": [("GBA 游戏文件", "*.gba")],
    "json": [("配置或报告", "*.json")],
    "core": [("模拟器核心库", "*.dll *.so *.dylib")],
}
OUTPUT_TYPES = {
    "output_json": (".json", [("数据报告", "*.json")]),
    "output_rom": (".gba", [("GBA 游戏文件", "*.gba")]),
    "output_dir": ("", [("所有文件", "*.*")]),
}
_REPORT_LABELS = {
    "status": "状态", "format": "报告格式", "version": "工具版本", "summary": "汇总", "checks": "校验项目",
    "plan": "预检结果", "verification": "验证报告", "blueprint": "内容蓝图", "count": "数量", "counts": "数量统计",
    "total": "总数", "passed": "通过", "failed": "失败", "skipped": "跳过", "ok": "通过",
    "source_sha256": "基准校验指纹", "working_sha256": "工作数据校验指纹", "output_sha256": "产物校验指纹",
    "source_unchanged": "原始 ROM 完整", "emulator_verified": "已验证模拟器运行", "read_only": "只读检查",
    "temporary_outputs_removed": "临时产物已清理", "limitations": "检查范围", "warnings": "提示", "errors": "错误",
    "applied": "已应用", "expected": "期望值", "actual": "实际值", "evidence": "核对依据", "name": "名称",
    "rom": "游戏文件", "rom_sha256": "游戏文件校验指纹", "core": "模拟器核心", "core_version": "核心版本",
    "core_sha256": "核心校验指纹", "frames": "运行帧数", "video_frames": "画面帧数", "unique_video_frames": "不同画面数",
    "pixel_format": "像素格式", "last_frame_nonblack_pixels": "末帧非黑色像素数", "unchanged_frames": "画面未变化的帧数",
    "scope": "检查范围说明", "presses": "按键序列", "output": "输出路径", "output_project": "新工程",
    "candidate": "候选 ROM", "verified_rom": "已核实的基准 ROM", "size": "大小（字节）", "sha256": "校验指纹",
    "verified_sha256": "已核实的指纹", "same_fingerprint": "与基准指纹一致", "differing_bytes": "相异字节数",
    "evidence_groups": "依据分组", "checked": "已检查", "mismatched": "有差异", "mismatched_evidence": "不符的依据",
    "structural": "结构检查", "construction": "组件初始化检查", "component": "组件", "error": "错误详情",
    "verdict": "核对结论", "safe_to_register_as_verified": "布局核对通过", "failed_count": "不符项目数",
    "byte_evidence_ok": "字节核对通过", "structural_ok": "结构核对通过", "construction_ok": "组件初始化通过",
    "move_effect_count": "招式效果种类数", "move_effects": "招式效果分组", "effect": "原生效果编号",
    "unique_identifiable_templates": "可唯一识别的招式模板数", "template_ids": "可用招式模板", "templates": "招式模板详情",
    "samples": "代表条目", "chances": "追加效果概率取值", "targets": "目标取值", "power": "威力", "type": "属性",
    "accuracy": "命中率", "chance": "追加效果概率", "target": "目标", "priority": "优先度", "flags": "标志位",
    "pp": "招式点数（PP）", "category": "分类", "animation": "动画地址", "fingerprint": "效果指纹",
    "animation_pointer_reuse": "被多个招式共用的动画指针数", "evolution_methods": "进化条件分组",
    "parameter": "条件参数", "parameter_range": "条件参数范围", "target_range": "目标宝可梦编号范围",
    "item_hold_effects": "道具携带效果分组", "wild_held_item_top": "常见携带道具（道具、槽位数）",
    "wild_held_item_nonzero_species": "设有野生携带道具的宝可梦数", "pockets": "背包分类", "item_types": "道具类型编号",
    "callback_variants": "回调组合数", "species": "宝可梦", "moves": "招式", "abilities": "特性", "items": "道具",
    "categories": "内容类别", "max_new_ids": "最多可新增的条数", "native_limits": "引擎上限",
    "reviewed_limits": "已核实的上限", "native_count_endpoints": "原生计数位置", "table_tails": "原生表末尾",
    "id_widths": "编号字段位宽", "recovery_space": "可回收空间", "literal_inventory": "立即数常量位置",
    "expansion_verdict": "扩容结论", "measured_native_envelope": "实测引擎范围", "first_new_id": "首个新增编号",
    "source_count": "基准条目数", "rows_per_new_id": "每个新增编号的行数", "bytes_per_new_id": "每个新增编号的字节数",
    "native_evidence": "原生依据", "raw_constant_candidates": "常量候选位置", "table_pointer_candidates": "表指针候选位置",
    "table_offset": "表偏移", "offset": "偏移", "raw_pointer_count": "原始指针候选数", "raw_pointer_offsets": "原始指针偏移",
    "meaning": "含义", "bytes": "字节", "safe_global_id_expansion_confirmed": "已确认全局编号可扩展",
    "placements": "遇敌配置", "slot": "槽位", "maps": "地图", "map_sections": "地图区域", "before": "修改前", "after": "修改后",
    "replaced_name": "原宝可梦名称", "species_probability_changes": "遇敌权重变化", "original_species_weights": "原有宝可梦权重",
    "before_percent": "原权重（%）", "after_percent": "新权重（%）", "standard_selector_weight_percent": "常规槽位权重（%）",
    "written": "写入数", "needed": "所需槽位数", "already_present": "已有条目", "structurally_verified": "结构校验通过",
    "tables": "数据表", "adapter_id": "适配器编号", "rom_size": "ROM 大小（字节）", "fingerprinted_ue55": "基准指纹已核实",
    "start": "起始文件偏移", "end": "结束文件偏移（不含）", "stride": "每行字节数", "extent_basis": "范围依据",
    "kind": "类别", "pointer_value": "GBA 地址", "reference_count": "匹配引用数", "references": "匹配引用明细",
    "source_reference_offsets": "基准 ROM 引用偏移", "scan": "扫描方式", "alignments": "对齐方式",
    "encoding": "编码方式", "code_references_verified": "程序引用已验证", "expansion_ready": "已确认可扩容",
    "word_aligned": "四字节对齐", "halfword_aligned": "两字节对齐", "location_kind": "所在位置类型",
    "region_labels": "已登记区域名称", "fill": "填充字节", "pointer_hits": "指针匹配数", "approved": "已授权",
}
_REPORT_STATES = {"ready": "可应用", "blocked": "有阻止应用的问题", "pass": "通过", "fail": "未通过",
                  "skipped": "跳过", "review": "需要复核"}


@dataclass
class ToolResult:
    returncode: int
    output: str
    error: str
    report: str | None
    preview: str | None = None


def report_preview(report, adapter=None):
    if isinstance(report, str):
        text = report
        try:
            report = json.loads(text)
        except (json.JSONDecodeError, RecursionError):
            return text
        if not isinstance(report, (dict, list)):
            return text

    if adapter is not None:
        @cache
        def reference(table, identifier):
            try:
                record = adapter.get_record(table, int(identifier))
            except (RomError, KeyError):
                record = {}
            label = _REPORT_LABELS[table]
            return f"{record_name(table, record, ue55=True, fallback='未识别' + label)} [ID {identifier}]"

        report["template_ids"] = [reference("moves", i) for i in report["template_ids"]]
        report["templates"] = {reference("moves", i): template for i, template in report["templates"].items()}
        for category, table in (("move_effects", "moves"), ("item_hold_effects", "items")):
            for group in report[category].values():
                group["samples"] = [reference(table, i) for i in group["samples"]]
        methods = {}
        for key, group in report["evolution_methods"].items():
            method = int(key)
            kind = PARAMETER_REFERENCES.get(method)
            table = {"道具": "items", "招式": "moves", "队伍宝可梦": "species"}.get(kind)
            for row in group["samples"]:
                row["species"] = reference("species", row["species"])
                row["target"] = reference("species", row["target"])
                parameter = row["parameter"]
                if table:
                    row["parameter"] = reference(table, parameter)
                elif kind == "招式属性":
                    name = identifier_label("moves", "type", parameter)
                    row["parameter"] = name if "[ID " in name else f"{name} [ID {parameter}]"
                elif method in PARAMETER_NAMES:
                    row["parameter"] = f"{PARAMETER_NAMES[method]} {parameter}"
            name = EVOLUTION_METHOD_NAMES.get(method, "未识别的进化条件")
            methods[f"{name} [ID {method}]"] = group
        report["evolution_methods"] = methods
        report["wild_held_item_top"] = [[reference("items", i) if i else "未携带 [ID 0]", count]
                                       for i, count in report["wild_held_item_top"]]

    def translate(value, key=""):
        if isinstance(value, dict):
            return {_REPORT_LABELS.get(k, k): translate(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [translate(entry, key) for entry in value]
        if type(value) is bool:
            return "是" if value else "否"
        if key == "status" and isinstance(value, str):
            return _REPORT_STATES.get(value, value)
        if adapter is not None and type(value) is int:
            choices = {"targets": ("moves", "target"), "target": ("moves", "target"), "type": ("moves", "type"),
                       "category": ("moves", "category"), "pockets": ("items", "pocket")}
            if key in choices:
                name = identifier_label(*choices[key], value)
                return name if "[ID " in name else f"{name} [ID {value}]"
        return value

    return json.dumps(translate(report), ensure_ascii=False, indent=2)


def run_tool(tool, values):
    with TemporaryDirectory(prefix="gba-tool-report-") as temporary:
        values = dict(values)
        if any(field.key == "report" for field in FIELDS[tool]) and not values.get("report", "").strip():
            values["report"] = str(Path(temporary) / "report.json")
        if values.get("project", "").strip() and not values.get("working_sha256", "").strip():
            project = ROOT / Path(values["project"].strip()).expanduser()
            values["working_sha256"] = json.loads(_read_journal(project / "project.json"))["working_sha256"]
        arguments = tool_arguments(tool, values, cwd=ROOT)
        command = tool_command(tool, arguments)
        result = subprocess.run(
            command, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
        path = values.get("report")
        report = None
        if path:
            path = ROOT / Path(path.strip()).expanduser()
            if path.is_file():
                report = path.read_text(encoding="utf-8-sig")
        adapter = None
        if tool == "audit-content" and report and result.returncode == 0:
            try:
                baseline = ROOT / Path(values["baseline"].strip()).expanduser()
                adapter = detect_adapter(RomImage.from_file(baseline))
            except (OSError, RomError):
                pass
        preview = report_preview(report or result.stdout, adapter)
        return ToolResult(result.returncode, result.stdout, result.stderr, report, preview)


class DevelopmentTools(tk.Toplevel):
    def __init__(self, parent, context, *, blueprint=None):
        super().__init__(parent)
        self.title("开发工具")
        self.transient(parent)
        width = min(1060, parent.winfo_screenwidth() - 64)
        height = min(760, parent.winfo_screenheight() - 88)
        self.geometry(f"{width}x{height}")
        self.minsize(min(800, width), min(600, height))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.context = context
        self.busy = False
        self.result = None
        self.variables = {}
        self.values = {}
        self.tool = None
        self.summary = {key: summary for group in TOOLS.values()
                        for key, (_, summary) in group.items()}

        page = ttk.Frame(self, padding=14)
        page.pack(fill="both", expand=True)
        page.columnconfigure(1, weight=1)
        page.rowconfigure(1, weight=1)
        title = ttk.Frame(page)
        title.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        project = context.get("project")
        project_text = f"当前工程  {project}" if project else "尚未打开工程"
        ttk.Label(title, text=project_text, style="Muted.TLabel").pack(side="left")
        self.blueprint_button = ttk.Button(title, text="内容蓝图", command=blueprint)
        self.blueprint_button.pack(side="right")
        if blueprint is None:
            self.blueprint_button.state(["disabled"])
        self.blueprint = blueprint

        self.tree = ttk.Treeview(page, show="tree", selectmode="browse", height=15)
        self.tree.column("#0", width=173, stretch=False)
        self.tree.grid(row=1, column=0, sticky="ns", padx=(0, 14))
        self.tree.bind("<<TreeviewSelect>>", self._select)
        for group, tools in TOOLS.items():
            category = self.tree.insert("", "end", text=group, open=True)
            for tool in tools:
                self.tree.insert(category, "end", iid=tool, text=TOOL_LABELS[tool])

        details = ttk.Frame(page)
        details.grid(row=1, column=1, sticky="nsew")
        details.columnconfigure(0, weight=1)
        details.rowconfigure(3, weight=1)
        self.heading = ttk.Label(details, style="Section.TLabel")
        self.heading.grid(row=0, column=0, sticky="w")
        self.description = ttk.Label(details, style="Muted.TLabel")
        self.description.grid(row=1, column=0, sticky="w", pady=(4, 8))
        self.form = ttk.Frame(details)
        self.form.columnconfigure(1, weight=1)
        self.form.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        result_box = ttk.LabelFrame(details, text="结果预览", padding=6)
        result_box.grid(row=3, column=0, sticky="nsew")
        self.output = tk.Text(result_box, width=1, height=6, wrap="word", state="disabled",
                              padx=5, pady=4, background="white")
        scrollbar = ttk.Scrollbar(result_box, orient="vertical", command=self.output.yview)
        self.output.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)
        footer = ttk.Frame(details)
        footer.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        self.run_button = ttk.Button(footer, text="运行", style="Primary.TButton", command=self.start)
        self.run_button.pack(side="left")
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=70)
        self.status = tk.StringVar(self)
        ttk.Label(footer, textvariable=self.status, style="Muted.TLabel").pack(side="left", padx=8)
        self.export_button = ttk.Button(footer, text="保存原始结果…", command=self.export)
        self.close_button = ttk.Button(footer, text="关闭", command=self.close)
        self.close_button.pack(side="right")
        self.export_button.pack(side="right", padx=(0, 5))
        self.export_button.state(["disabled"])
        first = next(iter(TOOL_LABELS))
        self.tree.selection_set(first)
        self.tree.focus(first)
        self._select()
        self.tree.focus_set()
        self.bind("<Escape>", lambda _event: self.close())
        self.grab_set()

    def _select(self, _event=None):
        selection = self.tree.selection()
        if not selection or selection[0] not in FIELDS:
            return
        tool = selection[0]
        if self.busy:
            if tool != self.tool:
                self.tree.selection_set(self.tool)
            return
        if tool == self.tool:
            return
        if self.tool is not None:
            self.values[self.tool] = {key: value.get() for key, value in self.variables.items()}
        self.tool = tool
        self.heading.configure(text=TOOL_LABELS[tool])
        description = self.summary[tool]
        if tool.startswith("import-"):
            description += "。留空新项目路径时只生成预检报告。"
        self.description.configure(text=description)
        for widget in self.form.winfo_children():
            widget.destroy()
        self.variables = {}
        remembered = self.values.get(tool, {})
        for row, field in enumerate(FIELDS[tool]):
            value = tk.StringVar(self, value=remembered.get(field.key, self.context.get(field.default, "")))
            self.variables[field.key] = value
            ttk.Label(self.form, text=field.label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
            ttk.Entry(self.form, textvariable=value).grid(row=row, column=1, sticky="ew", pady=3)
            if field.kind in INPUT_TYPES or field.kind in OUTPUT_TYPES or field.kind == "project":
                ttk.Button(self.form, text="浏览…", command=lambda f=field: self._browse(f)).grid(
                    row=row, column=2, padx=(6, 0), pady=3)
        if "project" in self.variables:
            self.variables["project"].trace_add("write", self._project_changed)
        self.result = None
        self._display("")
        self.export_button.state(["disabled"])
        self.status.set("报告路径可留空。" if "report" in self.variables else "")

    def _project_changed(self, *_):
        self.variables["working_sha256"].set("")

    def _browse(self, field):
        value = self.variables[field.key]
        current = value.get() or self.context.get("project") or str(ROOT)
        current = Path(current)
        options = {"parent": self, "title": field.label,
                   "initialdir": str(current if current.is_dir() else current.parent)}
        if field.kind == "project":
            path = filedialog.askdirectory(**options)
        elif field.kind in OUTPUT_TYPES:
            extension, filetypes = OUTPUT_TYPES[field.kind]
            path = filedialog.asksaveasfilename(**options, defaultextension=extension, filetypes=filetypes)
        else:
            path = filedialog.askopenfilename(**options, filetypes=INPUT_TYPES[field.kind])
        if path:
            value.set(path)

    def _display(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)
        self.output.configure(state="disabled")

    def _set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for widget in self.form.winfo_children():
            if isinstance(widget, (ttk.Entry, ttk.Button)):
                widget.configure(state=state)
        self.run_button.configure(state=state)
        self.close_button.configure(state=state)
        if self.blueprint is not None:
            self.blueprint_button.configure(state=state)
        self.export_button.state(["disabled"])
        if busy:
            self.progress.pack(side="left")
            self.progress.start(35)
        else:
            self.progress.stop()
            self.progress.pack_forget()

    def start(self):
        if self.busy:
            return
        tool = self.tool
        values = {key: item.get() for key, item in self.variables.items()}
        pending = SimpleQueue()
        self.result = None
        self._display("")
        self._set_busy(True)
        self.status.set("正在运行…")

        def work():
            try:
                pending.put(run_tool(tool, values))
            except Exception as error:
                pending.put(error)

        def poll():
            try:
                result = pending.get_nowait()
            except Empty:
                self.after(80, poll)
                return
            self._set_busy(False)
            if isinstance(result, Exception):
                self.status.set("未完成")
                self._display(str(result))
                return
            self.result = result
            report = result.report or result.output
            preview = result.preview if result.preview is not None else report
            self._display("\n\n".join(part.strip() for part in (preview, result.error) if part.strip()))
            if result.returncode == 0:
                self.status.set("运行完成")
            elif tool == "audit-variant" and result.report and result.returncode == 1:
                self.status.set("检测完成 · 发现布局差异")
            else:
                self.status.set(f"需要检查 · 退出码 {result.returncode}")
            if report or result.error:
                self.export_button.state(["!disabled"])

        Thread(target=work, daemon=True).start()
        self.after(80, poll)

    def export(self):
        if self.result is None:
            return
        result = self.result
        suffix = ".json" if result.report is not None else ".txt"
        path = filedialog.asksaveasfilename(parent=self, title="保存结果", defaultextension=suffix,
                                            initialfile=f"{self.tool}{suffix}")
        if path:
            try:
                text = result.report if result.report is not None else "\n".join(
                    item.rstrip() for item in (result.output, result.error) if item)
                atomic_write(path, text.encode("utf-8"))
            except (OSError, ValueError) as error:
                messagebox.showerror("保存结果失败", str(error), parent=self)
            else:
                self.status.set("结果已保存")

    def close(self):
        if self.busy:
            self.status.set("任务正在运行，完成后可关闭。")
            return False
        self.destroy()
        return True
