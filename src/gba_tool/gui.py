"""Tk editor for verified adapter tables; all mutations go through Project."""

import base64
from concurrent.futures import CancelledError
import hashlib
import json
import math
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from . import __version__
from .adapters import UltimateEmerald55Adapter
from .gui_choices import TYPE_NAMES, identifier_label, options_for, record_name
from .gui_forms import FormIndex, FormPreviewPanel
from .gui_labels import (
    FIELD_GROUPS, FIELD_LABELS, FIELD_SLOTS, LEARNING_TABLES, MOVE_CATALOGS, SPECIES_TABLES, TABLE_LABELS,
    explain_native_field, field_label, index_records, ordered_tables,
)
from .gui_learnsets import LearnsetPanel, catalog_slot_label, supported_sources
from .gui_resources import RESOURCE_NAMES, cry_details, resource_details
from .gui_stats import StatEditor


BACKGROUND = "#e9eef6"
SURFACE = "#ffffff"
INK = "#142239"
MUTED = "#50617b"
BORDER = "#cfdaea"
ACCENT = "#2149b2"
HEADER = "#14233e"
TYPE_COLORS = {
    "草": "#dcefdc", "火": "#ffe4dc", "水": "#deebff", "电": "#fff0bf", "冰": "#dcf3f5",
    "毒": "#efdef8", "地面": "#f4e7d2", "飞行": "#e7e7ff", "虫": "#e8efcf",
    "钢": "#e2e9f0", "妖精": "#f9e2ef", "龙": "#e5e0ff", "恶": "#e9e4e2",
    "超能力": "#f9e1ee", "格斗": "#f9e0dc", "幽灵": "#e9e0f6", "岩石": "#eee7d5",
}

ADDITION_RULES = {
    "species": {"manager": "species_addition", "id": 1200,
                "inherit": "固定继承妙蛙种子模板（内部编号 1）的数据、关联资源和全国图鉴编号。",
                "space": "关联表扩展需要足够的已核实且授权空间。"},
    "moves": {"manager": "move_addition", "id": 938,
              "inherit": "固定继承拍击模板（招式编号 1）的效果与动画。",
              "space": "招式表和描述扩展需要足够的已核实且授权空间。"},
    "items": {"manager": "item_addition", "id": 800,
              "inherit": "固定继承强制锻炼器（道具编号 181）的携带效果、使用逻辑和图标。",
              "space": "图标表需要 6,408 字节连续已授权空间；自定义说明另需空间。"},
    "abilities": {"manager": "ability_addition", "id": 342,
                  "inherit": "固定真实土食效果：使地面属性招式无效，并回复最大体力的 1/4；不能使用任意效果脚本。",
                  "space": "特性目录和原生效果扩展需要足够的已核实且授权空间。",
                  "name": "土食", "description": "使地面属性招式无效，并回复最大体力的四分之一。"},
}


def configure_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    family = ("Microsoft YaHei UI" if root.tk.call("tk", "windowingsystem") == "win32"
              else font.nametofont("TkDefaultFont", root=root).actual("family"))
    regular = (family, 10)
    style.configure(".", font=regular, foreground=INK, background=SURFACE, bordercolor=BORDER)
    style.configure("Workspace.TFrame", background=BACKGROUND)
    style.configure("Workspace.TPanedwindow", background=BACKGROUND)
    style.configure("Header.TFrame", background=HEADER)
    style.configure("Title.TLabel", background=HEADER, foreground=SURFACE, font=(family, 17, "bold"))
    style.configure("Context.TLabel", background=HEADER, foreground="#d4e1f7")
    style.configure("Section.TLabel", font=(family, 11, "bold"))
    style.configure("Record.TLabel", font=(family, 19, "bold"))
    style.configure("FieldGroup.TLabel", foreground="#254481", font=(family, 11, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Status.TLabel", foreground=MUTED, background=BACKGROUND)
    style.configure("TButton", padding=(9, 6), background="#f1f5fb", bordercolor=BORDER)
    style.map("TButton", background=[("disabled", "#f1f3f6"), ("pressed", "#d9e5fa"),
                                   ("active", "#e4edfa")],
              foreground=[("disabled", "#718096")])
    style.configure("Primary.TButton", background=ACCENT, foreground=SURFACE, bordercolor=ACCENT)
    style.map("Primary.TButton", background=[("disabled", "#e5eaf3"), ("pressed", "#163c86"),
                                           ("active", "#1c489e")],
              foreground=[("disabled", MUTED)])
    style.configure("TMenubutton", padding=(9, 6), background="#f1f5fb", bordercolor=BORDER)
    style.configure("TEntry", padding=(5, 4), fieldbackground="#f6f8fc")
    style.configure("TCombobox", padding=(5, 4), fieldbackground="#f6f8fc")
    style.map("TCombobox", fieldbackground=[("disabled", "#e5eaf3"), ("readonly", "#f6f8fc")])
    style.configure("TNotebook", background=BACKGROUND, borderwidth=0, tabmargins=(0, 0, 0, 4))
    style.configure("TNotebook.Tab", background="#e4ebf7", padding=(13, 8))
    style.map("TNotebook.Tab", background=[("selected", SURFACE), ("active", "#dce9ff")],
              foreground=[("selected", "#163c86")])
    style.configure("Treeview", rowheight=30, fieldbackground=SURFACE, borderwidth=0)
    style.configure("Treeview.Heading", padding=(7, 6), background=BACKGROUND, font=(family, 10, "bold"))
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", SURFACE)])
    return regular


def format_value(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def parse_value(text, original):
    """Parse according to the existing field, leaving binary limits to the adapter."""
    if isinstance(original, str):
        return text
    if type(original) is int:
        value = text.strip()
        base = 0 if value.lstrip("+-").lower().startswith(("0x", "0b", "0o")) else 10
        return int(value, base)
    value = json.loads(text)
    if original is not None and type(value) is not type(original):
        raise ValueError(f"字段需要 {type(original).__name__}，实际为 {type(value).__name__}")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("数值必须是有限数")
    return value


class RecordPicker(simpledialog.Dialog):
    def __init__(self, parent, title, prompt, options, reset, filter_options):
        self.prompt = prompt
        self.options = options
        self.reset = reset
        self.filter_options = filter_options
        super().__init__(parent, title)

    def body(self, frame):
        ttk.Label(frame, text=self.prompt + "\n可输入名称或编号筛选，然后从列表选择。",
                  justify="left", wraplength=450).pack(anchor="w", padx=8, pady=8)
        self.picker = ttk.Combobox(frame, values=list(self.options), width=46)
        self.picker.pack(fill="x", padx=8)
        self.picker.configure(postcommand=lambda: self.reset(self.picker, self.options))
        self.picker.bind("<KeyRelease>", lambda _event: self.filter_options(self.picker, self.options))
        return self.picker

    def buttonbox(self):
        buttons = ttk.Frame(self, padding=10)
        buttons.pack(anchor="e")
        ttk.Button(buttons, text="取消", command=self.cancel).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="确认", command=self.ok).pack(side="left")
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)

    def validate(self):
        if self.picker.get() in self.options:
            return True
        messagebox.showinfo("选择条目", "请从列表选择名称与编号。", parent=self)
        return False

    def apply(self):
        self.result = self.options[self.picker.get()]


class Editor(ttk.Frame):
    def __init__(self, root):
        self.ui_font = configure_styles(root)
        super().__init__(root, padding=12, style="Workspace.TFrame")
        self.root = root
        self.project = None
        self.directory = None
        self.active_table = None
        self.record_id = None
        self.record = None
        self.move_origin = None
        self.fields = {}
        self.structured_fields = {}
        self.choice_fields = {}
        self.choice_catalogs = {}
        self.choice_descriptions = {}
        self.original_text = {}
        self.records = []
        self.indexes = {}
        self.resources = []
        self.resource_kinds = {}
        self.resource_error = ""
        self.cry_info = None
        self.table_choices = {}
        self.saved_stamp = ()
        self.saved_working_sha256 = ""
        self.last_built_rom = None
        self.development_window = None
        self._selecting = False
        self.pack(fill="both", expand=True)
        available_width = root.winfo_screenwidth() - 48
        available_height = root.winfo_screenheight() - 96
        root.geometry(f"{min(1240, available_width)}x{min(820, available_height)}")
        root.minsize(min(850, available_width), min(610, available_height))
        root.protocol("WM_DELETE_WINDOW", lambda: self._run(self.close))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.buttons = {}
        self.menu_items = {}
        header = ttk.Frame(self, style="Header.TFrame", padding=(16, 9))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="究极绿宝石开发工具", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        self.project_context = tk.StringVar()
        ttk.Label(header, textvariable=self.project_context, style="Context.TLabel").grid(row=0, column=1, sticky="e", padx=(12, 0))
        toolbar = ttk.Frame(self, padding=(10, 6))
        toolbar.grid(row=1, column=0, sticky="ew", pady=(7, 8))
        toolbar.columnconfigure(7, weight=1)
        actions = [
            ("new", "打开 ROM", self.new_project), ("open", "打开项目", self.open_project),
            ("latest", "打开最新交付版", self.open_latest),
            ("save", "保存项目", self.save_project), ("build", "构建 ROM", self.build),
            ("undo", "撤销", self.undo), ("redo", "重做", self.redo),
        ]
        for column, (key, label, action) in enumerate(actions):
            button = ttk.Button(toolbar, text=label, width=0, command=lambda f=action: self._run(f),
                                style="Primary.TButton" if key == "save" else "TButton")
            button.grid(row=0, column=column, padx=(0, 12 if key in ("latest", "build") else 5))
            self.buttons[key] = button
        tools_button = ttk.Button(toolbar, text="开发工具", width=0,
                                  command=lambda: self._run(self.show_development_tools))
        tools_button.grid(row=0, column=8, padx=(0, 5), sticky="e")
        self.buttons["development"] = tools_button
        more = ttk.Menubutton(toolbar, text="更多", width=0)
        more.grid(row=0, column=9, sticky="e")
        menu = tk.Menu(more, tearoff=False, font=self.ui_font)
        more.configure(menu=menu)
        sections = (
            (("export", "导出当前表（JSON / CSV）", self.export_table),
             ("import", "导入当前表（JSON / CSV）", self.import_table),
             ("patch_create", "生成补丁", self.create_patch),
             ("patch_apply", "应用补丁", self.apply_patch)),
            (("validate", "校验工程", self.validate), ("analysis", "开发分析", self.show_analysis),
             ("capacity", "容量扩容", self.show_capacity), ("gen9", "第九世代资料", self.show_gen9),
             ("reference_import", "朱紫参考导入", self.show_reference_import)),
            (("help", "使用说明", self.show_help),),
        )
        for section in sections:
            if self.menu_items:
                menu.add_separator()
            for key, label, action in section:
                menu.add_command(label=label, command=lambda f=action: self._run(f))
                self.menu_items[key] = (menu, menu.index("end"))
        for shortcut, button in (("<Control-Shift-O>", "latest"), ("<Control-s>", "save")):
            root.bind(shortcut, lambda _event, key=button: self.invoke_shortcut(key))
        panes = ttk.Panedwindow(self, orient="horizontal", style="Workspace.TPanedwindow")
        panes.grid(row=2, column=0, sticky="nsew")
        browser = ttk.Frame(panes, width=320, padding=12)
        browser.columnconfigure(0, weight=1)
        browser.rowconfigure(5, weight=1)
        ttk.Label(browser, text="数据表", style="Section.TLabel").grid(row=0, column=0, sticky="w", columnspan=2)
        self.table_name = tk.StringVar()
        self.table_box = ttk.Combobox(browser, textvariable=self.table_name, state="disabled", width=23)
        self.table_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 12))
        self.table_box.bind("<<ComboboxSelected>>", lambda event: self._run(self.select_table))
        self.search_caption = tk.StringVar(value="按名称或编号搜索")
        ttk.Label(browser, textvariable=self.search_caption, style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", columnspan=2)
        self.search = tk.StringVar()
        self.search_entry = ttk.Entry(browser, textvariable=self.search)
        self.search_entry.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 8))
        self.search.trace_add("write", lambda *args: self.refresh_entries())
        self.type_filter = tk.StringVar(value="全部属性")
        self.type_filter_ids = {name: identifier for identifier, name in TYPE_NAMES.items()}
        self.type_filter_box = ttk.Combobox(browser, textvariable=self.type_filter,
                                           values=("全部属性", *self.type_filter_ids), state="readonly")
        self.type_filter_box.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.type_filter_box.grid_remove()
        self.type_filter_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh_entries())
        self.entries = ttk.Treeview(browser, columns=("id", "name", "detail"), displaycolumns=("id", "name"),
                                    show="headings", selectmode="browse")
        self.entries.heading("id", text="编号")
        self.entries.heading("name", text="名称", anchor="w")
        self.entries.column("id", width=52, stretch=False, anchor="center")
        self.entries.column("name", width=112, minwidth=70)
        self.entries.column("detail", width=49, stretch=False, anchor="center")
        self.entries.tag_configure("alternate", background="#f3f6fb")
        self.entries.grid(row=5, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(browser, orient="vertical", command=self.entries.yview)
        scrollbar.grid(row=5, column=1, sticky="ns")
        self.entries.configure(yscrollcommand=scrollbar.set)
        self.entries.bind("<<TreeviewSelect>>", lambda event: self._run(self.select_record))
        self.entry_count = tk.StringVar()
        ttk.Label(browser, textvariable=self.entry_count, style="Muted.TLabel").grid(row=6, column=0, sticky="w", pady=(7, 0))
        panes.add(browser, weight=0)
        root.bind("<Control-f>", self.focus_search)
        detail = ttk.Frame(panes, style="Workspace.TFrame")
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(1, weight=1)
        panes.add(detail, weight=2)
        identity = ttk.Frame(detail, padding=(16, 7))
        identity.grid(row=0, column=0, sticky="ew", pady=(0, 7))
        identity.columnconfigure(1, weight=1)
        self.portrait = ttk.Label(identity)
        self.portrait.grid(row=0, column=0, rowspan=2, padx=(0, 10))
        self.portrait.grid_remove()
        self.portrait_image = None
        self.record_label = tk.StringVar(value="打开一个工程")
        ttk.Label(identity, textvariable=self.record_label,
                  style="Record.TLabel").grid(row=0, column=1, sticky="w")
        self.record_meta = tk.StringVar()
        metadata = ttk.Frame(identity)
        metadata.grid(row=1, column=1, sticky="w", pady=(3, 0))
        ttk.Label(metadata, textvariable=self.record_meta, style="Muted.TLabel").pack(side="left")
        self.type_badges = ttk.Frame(metadata)
        self.type_badges.pack(side="left", padx=(8, 0))
        self.record_links = ttk.Frame(identity)
        self.record_links.grid(row=0, column=2, rowspan=2, sticky="e")
        self.notebook = ttk.Notebook(detail)
        self.notebook.grid(row=1, column=0, sticky="nsew")
        self.edit_tab = edit_tab = ttk.Frame(self.notebook, padding=(14, 10))
        edit_tab.columnconfigure(0, weight=1)
        edit_tab.rowconfigure(0, weight=1)
        self.notebook.add(edit_tab, text="资料与数值")
        canvas = tk.Canvas(edit_tab, background=SURFACE, highlightthickness=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        field_scroll = ttk.Scrollbar(edit_tab, orient="vertical", command=canvas.yview)
        field_scroll.grid(row=0, column=1, sticky="ns")
        canvas.configure(yscrollcommand=field_scroll.set)
        self.form = ttk.Frame(canvas)
        self.form.columnconfigure(1, weight=1)
        window = canvas.create_window((0, 0), window=self.form, anchor="nw")
        self.form.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        self.field_canvas = canvas
        canvas.bind("<MouseWheel>", self.scroll_fields)
        self.field_hint = tk.StringVar(value="整数支持十进制和 0x 十六进制；列表 / 对象使用 JSON。")
        field_help = ttk.Label(edit_tab, textvariable=self.field_hint, style="Muted.TLabel")
        field_help.grid(row=1, column=0, sticky="w", pady=8)

        def wrap_labels(event):
            width = max(180, event.width - 44)
            field_help.configure(wraplength=width)

        edit_tab.bind("<Configure>", wrap_labels)
        edit_actions = ttk.Frame(edit_tab)
        edit_actions.grid(row=2, column=0, sticky="ew")
        edit_actions.columnconfigure(1, weight=1)
        self.buttons["add"] = ttk.Button(edit_actions, text="新增条目", command=lambda: self._run(lambda: self.new_entry(self.active_table)))
        self.buttons["add"].grid(row=0, column=0, sticky="w")
        self.buttons["copy"] = ttk.Button(edit_actions, text="复制到现有条目", command=lambda: self._run(self.copy_record))
        self.buttons["copy"].grid(row=0, column=2, padx=(8, 8))
        self.buttons["edit"] = ttk.Button(edit_actions, text="应用字段修改", command=lambda: self._run(self.save_record), style="Primary.TButton")
        self.buttons["edit"].grid(row=0, column=3)
        self.learnsets = LearnsetPanel(self.notebook, on_change=self.update_state, run=self._run,
                                       on_apply=self.save_record,
                                       open_move=self.open_learned_move)
        self.notebook.add(self.learnsets, text="学习招式")
        self.form_preview = FormPreviewPanel(self.notebook, run=self._run,
                                            open_species=lambda identifier: self.jump_to_record("species", identifier))
        self.notebook.add(self.form_preview, text="形态预览")
        self.resource_tab = resource_tab = ttk.Frame(self.notebook, padding=12)
        resource_tab.columnconfigure(0, weight=1)
        resource_tab.rowconfigure(2, weight=1)
        self.notebook.add(resource_tab, text="精灵与资源")
        self.resource_kind = tk.StringVar()
        self.resource_box = ttk.Combobox(resource_tab, textvariable=self.resource_kind, state="disabled")
        self.resource_box.grid(row=0, column=0, sticky="ew")
        self.resource_box.bind("<<ComboboxSelected>>", lambda event: self._run(self.show_resource))
        preview_options = ttk.Frame(resource_tab)
        preview_options.grid(row=1, column=0, sticky="ew", pady=8)
        preview_options.columnconfigure(3, weight=1)
        self.zoom_label = ttk.Label(preview_options, text="缩放")
        self.zoom_label.grid(row=0, column=0, padx=(0, 6))
        self.resource_zoom = tk.StringVar(value="2")
        self.resource_zoom_box = ttk.Combobox(preview_options, textvariable=self.resource_zoom, values=("1", "2", "4"), width=3, state="readonly")
        self.resource_zoom_box.grid(row=0, column=1, padx=(0, 10))
        self.resource_zoom_box.bind("<<ComboboxSelected>>", lambda event: self._run(self.show_resource))
        self.resource_shiny = tk.BooleanVar(value=False)
        self.resource_shiny_box = ttk.Checkbutton(preview_options, text="异色预览", variable=self.resource_shiny, command=lambda: self._run(self.show_resource))
        self.resource_shiny_box.grid(row=0, column=2)
        self.resource_preview_hint = tk.StringVar()
        ttk.Label(preview_options, textvariable=self.resource_preview_hint, style="Muted.TLabel").grid(row=0, column=3, sticky="e")
        preview = ttk.Frame(resource_tab)
        preview.grid(row=2, column=0, sticky="nsew")
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(0, weight=1)
        self.resource_preview = tk.Canvas(preview, width=280, height=220, background=BACKGROUND, highlightthickness=0)
        self.resource_preview.grid(row=0, column=0, sticky="nsew")
        preview_x = ttk.Scrollbar(preview, orient="horizontal", command=self.resource_preview.xview)
        preview_x.grid(row=1, column=0, sticky="ew")
        preview_y = ttk.Scrollbar(preview, orient="vertical", command=self.resource_preview.yview)
        preview_y.grid(row=0, column=1, sticky="ns")
        self.resource_preview.configure(xscrollcommand=preview_x.set, yscrollcommand=preview_y.set)
        self.resource_image = None
        self.resource_info = tk.Text(resource_tab, height=7, width=45, wrap="word", state="disabled",
                                     font=self.ui_font, background=BACKGROUND, foreground=INK, padx=8, pady=6, relief="flat")
        self.resource_info.grid(row=3, column=0, sticky="ew", pady=8)
        resource_actions = ttk.Frame(resource_tab)
        resource_actions.grid(row=4, column=0, sticky="e")
        for key, label, action in [("resource_export", "导出资源", self.export_resource), ("resource_import", "导入资源", self.import_resource), ("resource_copy", "复用其他物种资源", self.copy_resource)]:
            self.buttons[key] = ttk.Button(resource_actions, text=label, command=lambda f=action: self._run(f))
            self.buttons[key].pack(side="left", padx=4)
        self.cry_tab = cry_tab = ttk.Frame(self.notebook, padding=12)
        cry_tab.columnconfigure(0, weight=1)
        cry_tab.rowconfigure(2, weight=1)
        self.notebook.add(cry_tab, text="叫声")
        ttk.Label(cry_tab, text="导出原始叫声，或复用已有采样。", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.cry_reverse = tk.BooleanVar(value=False)
        ttk.Checkbutton(cry_tab, text="读取反向采样（离线）", variable=self.cry_reverse,
                        command=lambda: self._run(self.refresh_cry)).grid(row=1, column=0, sticky="w", pady=8)
        self.cry_details = tk.Text(cry_tab, height=15, width=45, wrap="word", state="disabled",
                                   font=self.ui_font, background=BACKGROUND, foreground=INK, padx=8, pady=6, relief="flat")
        self.cry_details.grid(row=2, column=0, sticky="nsew")
        cry_actions = ttk.Frame(cry_tab)
        cry_actions.grid(row=3, column=0, sticky="e", pady=8)
        for key, label, action in [("cry_export", "导出 WAV", self.export_cry), ("cry_copy", "使用其他物种叫声", self.copy_cry)]:
            self.buttons[key] = ttk.Button(cry_actions, text=label, command=lambda f=action: self._run(f))
            self.buttons[key].pack(side="left", padx=4)
        self.status = tk.StringVar(value="打开最新交付版、已有项目，或选择 ROM 开始编辑。")
        status = ttk.Label(self, textvariable=self.status, anchor="w", style="Status.TLabel")
        status.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        status.bind("<Configure>", lambda event: status.configure(wraplength=event.width))
        self.notebook.hide(self.learnsets)
        self.notebook.hide(self.form_preview)
        self.notebook.hide(self.resource_tab)
        self.notebook.hide(self.cry_tab)
        self.notebook.bind("<<NotebookTabChanged>>", lambda _event: self._run(self.show_current_tab))
        self.update_state()

    def invoke_shortcut(self, key):
        self.buttons[key].invoke()
        return "break"

    def focus_search(self, _event=None):
        widget = self.learnsets.search if self.notebook.select() == str(self.learnsets) else self.search_entry
        if not widget.instate(["disabled"]):
            widget.focus_set()
            widget.selection_range(0, "end")
        return "break"

    def show_current_tab(self):
        selected = self.notebook.select()
        if selected == str(self.learnsets):
            self.learnsets.show()
        elif selected == str(self.form_preview):
            self.form_preview.show()
        elif selected == str(self.resource_tab):
            self.show_resource()

    def scroll_fields(self, event):
        if isinstance(event.widget, tk.Text) and int(event.widget.cget("height")) > 1:
            start, end = event.widget.yview()
            if (event.delta > 0 and start > 0) or (event.delta < 0 and end < 1):
                return None
        delta = -1 if event.delta > 0 else 1
        self.field_canvas.yview_scroll(delta, "units")
        return "break"

    def _run(self, action):
        try:
            return action()
        except Exception as exc:
            self.status.set(f"操作失败：{exc}")
            messagebox.showerror("操作失败", str(exc), parent=self.root)

    def _stamp(self):
        return tuple(self.project.rom.history) if self.project else ()

    def update_state(self):
        loaded = self.project is not None
        pending = loaded and self.form_changed()
        dirty = loaded and (self._stamp() != self.saved_stamp or pending)
        title = f"究极绿宝石开发工具 {__version__}"
        if loaded:
            name = self.directory.parent.name if self.directory.name == "project" else self.directory.name
            if name.startswith("ue56-next") and name.endswith("-development"):
                name = name.removeprefix("ue56-").removesuffix("-development")
            title += f" — {name}{' *' if dirty else ''}"
            self.project_context.set(f"{name} · {'有未保存修改' if dirty else '已保存'}")
        else:
            self.project_context.set("尚未打开工程")
        self.root.title(title)

        table_selected = loaded and self.active_table is not None
        record_selected = table_selected and self.record is not None
        rule = ADDITION_RULES.get(self.active_table)
        manager = getattr(self.project, rule["manager"], None) if rule else None
        can_add = manager is not None and manager.can_add
        add = self.buttons["add"]
        if can_add:
            add.configure(text=f"新增{TABLE_LABELS[self.active_table]}")
            add.grid()
        else:
            add.grid_remove()
        for key in ("edit", "copy"):
            button = self.buttons[key]
            if record_selected:
                button.grid()
            else:
                button.grid_remove()
        self.search_entry.configure(state="normal" if table_selected else "disabled")
        kind = self.resource_kinds.get(self.resource_kind.get())
        selected_resource = next((item for item in self.resources if item["kind"] == kind), None)
        resource_editable = selected_resource is not None and selected_resource.get("editable", True)
        enabled = {
            "new": True, "open": True, "latest": True, "help": True, "development": True, "save": dirty,
            "undo": loaded and bool(self.project.rom.history),
            "redo": loaded and bool(self.project.rom.future),
            "export": table_selected, "import": table_selected,
            "edit": record_selected and pending, "copy": record_selected, "add": can_add,
            "reference_import": table_selected and can_add,
            "resource_export": resource_editable, "resource_import": resource_editable, "resource_copy": resource_editable,
            "cry_export": self.cry_info is not None, "cry_copy": self.cry_info is not None and self.cry_info.get("editable", False),
        }
        for key, button in self.buttons.items():
            button.configure(state="normal" if enabled.get(key, loaded) else "disabled")
        for key, (menu, index) in self.menu_items.items():
            menu.entryconfigure(index, state="normal" if enabled.get(key, loaded) else "disabled")

    def _finish_form(self):
        if not self.form_changed():
            return True
        answer = messagebox.askyesnocancel("有待应用的修改", "是否应用当前条目的修改？", parent=self.root)
        if answer is None:
            return False
        if answer:
            self.save_record()
        elif self.record is not None:
            self.record = self.project.adapter.get_record(self.active_table, self.record_id)
            self.render_record()
            self.update_state()
        return True

    def form_changed(self):
        return (any(widget.get("1.0", "end-1c") != self.original_text[key] for key, widget in self.fields.items())
                or any(choice["variable"].get() != choice["original"]
                       for choices in self.choice_fields.values() for choice in choices)
                or any(editor.changed() for editor in self.structured_fields.values())
                or self.learnsets.has_changes())

    def _leave_project(self):
        if not self._finish_form():
            return False
        if self.project and self._stamp() != self.saved_stamp:
            answer = messagebox.askyesnocancel("未保存的项目", "是否保存项目后继续？", parent=self.root)
            if answer is None:
                return False
            if answer:
                self._save_project()
        return True

    def new_project(self):
        if not self._leave_project():
            return
        from .rom_profiles import discover_latest_delivery, discover_rom
        found = discover_latest_delivery() or discover_rom()
        options = {"parent": self.root, "title": "选择 GBA ROM",
                   "filetypes": [("GBA ROM", "*.gba"), ("所有文件", "*.*")]}
        if found is not None:
            options.update(initialdir=str(found.parent), initialfile=found.name)
        source = filedialog.askopenfilename(**options)
        if source:
            self.open_rom(source)

    def open_rom(self, source):
        from .rom_profiles import discover_delivery_by_sha256, fingerprint_diagnosis, profile_for
        source = Path(source).resolve(strict=True)
        with source.open("rb") as stream:
            fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
        if not profile_for(fingerprint)["writable"]:
            if (source.parent / "project" / "project.json").is_file():
                self.load_built_rom(source, fingerprint)
            else:
                published = discover_delivery_by_sha256(fingerprint)
                if published is None:
                    raise ValueError(
                        "找不到与该 ROM 匹配的发布工程。请打开标准交付版或选择其工程目录。\n\n"
                        + fingerprint_diagnosis(fingerprint))
                self.load_built_rom(source, fingerprint, published=published)
            return
        directory = filedialog.askdirectory(parent=self.root, title="选择用于保存新项目的空目录", mustexist=False)
        if directory:
            from .project import Project
            self.load_project(Project.create(source, directory), directory)

    def open_project(self):
        if not self._leave_project():
            return
        directory = filedialog.askdirectory(parent=self.root, title="选择项目目录")
        if directory:
            self.load_project(self._open_project(directory), directory)

    def open_latest(self):
        if not self._leave_project():
            return
        from .rom_profiles import ROOT, discover_latest_delivery
        source = discover_latest_delivery()
        if source is not None:
            with source.open("rb") as stream:
                fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
            self.load_built_rom(source, fingerprint, delivery=True)
        else:
            directory = ROOT / "workspace" / "default"
            if (directory / "project.json").is_file():
                self.load_project(self._open_project(directory), directory)
            else:
                raise ValueError(
                    "找不到可打开的工程：artifacts/ 下没有带构建报告的交付版，"
                    f"也没有默认工程 {directory}。\n"
                    "请用「打开项目」选择工程目录，或用「新建项目」从已验证的基准 ROM 建立工程。")

    def load_built_rom(self, source, fingerprint, *, delivery=False, published=None):
        reference = published or source
        directory = reference.parent / "project"
        report = None
        if delivery or published is not None:
            report = json.loads(reference.with_suffix(".gba.build.json").read_bytes())
            if not isinstance(report, dict) or report.get("output_sha256") != fingerprint:
                raise ValueError(f"{source.name} 与构建报告的 SHA-256 不一致。")
        project = self._open_project(directory)
        if project is None:
            return
        if report is not None and report.get("source_sha256") != project.rom.sha256:
            raise ValueError(f"{source.name} 的构建报告与工程基准不一致。")
        matches = hashlib.sha256(project.rom.data).hexdigest() == fingerprint
        if not matches and not delivery:
            raise ValueError(f"{source.name} 与配套工程的当前 SHA-256 不一致。可用「打开项目」查看工程当前内容。")
        self.load_project(project, directory)
        if matches:
            self.last_built_rom = source
        status = f"已加载 ROM：{source.name}" if matches else f"已打开当前工程，与交付 ROM {source.name} 的内容不同"
        self.status.set(f"{status} | 项目：{self.directory}")

    def _open_project(self, directory):
        from .project import Project
        result = SimpleQueue()
        updates = SimpleQueue()
        cancelled = Event()

        def progress_update(message):
            if cancelled.is_set():
                raise CancelledError()
            updates.put(message)

        def read_project():
            try:
                result.put(Project.open(directory, progress=progress_update, use_cache=True))
            except Exception as error:
                result.put(error)

        dialog = tk.Toplevel(self.root)
        dialog.title("正在打开项目")
        dialog.transient(self.root)
        phase = tk.StringVar(value="正在读取项目记录…")
        ttk.Label(dialog, textvariable=phase, padding=12, width=40).pack()
        started = monotonic()
        elapsed = tk.StringVar()
        ttk.Label(dialog, textvariable=elapsed).pack(pady=(0, 8))
        progress = ttk.Progressbar(dialog, mode="indeterminate", length=260)
        progress.pack(padx=12, pady=(0, 12))
        progress.start(40)

        def cancel():
            cancelled.set()
            progress.stop()
            dialog.destroy()

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        ttk.Button(dialog, text="取消", command=cancel).pack(pady=(0, 12))
        dialog.grab_set()
        dialog.focus_set()

        def check():
            if cancelled.is_set():
                return
            elapsed.set(f"已用时 {int(monotonic() - started)} 秒")
            while not updates.empty():
                phase.set(updates.get_nowait())
            if result.empty():
                self.root.after(100, check)
            else:
                progress.stop()
                dialog.destroy()

        Thread(target=read_project, daemon=True).start()
        check()
        if dialog.winfo_exists():
            dialog.wait_window()
        if cancelled.is_set():
            return None
        project = result.get_nowait()
        if isinstance(project, Exception):
            raise project
        return project

    def load_project(self, project, directory):
        if project is None:
            return
        self.project = project
        self.indexes.clear()
        self.choice_catalogs.clear()
        self.choice_descriptions.clear()
        self.directory = Path(directory)
        self.saved_stamp = self._stamp()
        self.saved_working_sha256 = hashlib.sha256(project.rom.data).hexdigest()
        self.last_built_rom = None
        tables = ordered_tables(project.adapter.tables)
        self.table_choices = {TABLE_LABELS.get(name, name): name for name in tables}
        self.table_box.configure(values=list(self.table_choices), state="readonly" if tables else "disabled")
        self.active_table = None
        self.record_id = None
        self.record = None
        self.fields.clear()
        self.choice_fields.clear()
        self.structured_fields.clear()
        self.table_name.set(next(iter(self.table_choices), ""))
        self.select_table()
        if self.active_table == "species" and callable(getattr(project.adapter, "record_index", None)):
            first = next((entry["id"] for entry in self.records if entry["id"] and entry.get("name")), None)
            if first is not None:
                self.entries.selection_set(str(first))
                self.select_record()
        header = project.rom.header_info()
        source_path = getattr(project, "source_path", None)
        source = Path(source_path).name if source_path else "base.gba"
        self.status.set(f"{project.adapter.name} | {header.get('title', '')} | {header.get('size', 0):,} 字节 | "
                         f"项目：{self.directory} | 来源：{source} | 写入基准：base.gba（已验证）")
        self.update_state()

    def select_table(self, *, focus_id=None):
        previous = self.active_table
        if previous and not self._finish_form():
            self.table_name.set(TABLE_LABELS.get(previous, previous))
            return False
        self.active_table = self.table_choices.get(self.table_name.get())
        if focus_id is None and previous in SPECIES_TABLES and self.active_table in SPECIES_TABLES:
            focus_id = self.record_id
        self.move_origin = None
        self.record_id = None
        self.record = None
        if self.active_table not in LEARNING_TABLES:
            self.notebook.add(self.edit_tab)
            self.notebook.select(self.edit_tab)
        self.render_record()
        self.field_canvas.yview_moveto(0)
        self.indexes.pop(self.active_table, None)
        if self.active_table == "species":
            self.indexes.pop("national_dex", None)
            self.indexes.pop("form_kinds", None)
        self.records = list(self.index(self.active_table).values()) if self.active_table else []
        self.type_filter.set("全部属性")
        species_table = self.active_table in SPECIES_TABLES
        show_type = species_table or self.active_table == "moves"
        move_catalog = self.active_table in MOVE_CATALOGS
        if show_type:
            self.type_filter_box.grid()
        else:
            self.type_filter_box.grid_remove()
        if show_type or move_catalog:
            self.entries.configure(displaycolumns=("id", "name", "detail"))
            self.entries.heading("detail", text="图鉴" if species_table else "属性" if self.active_table == "moves" else "目录来源")
            self.entries.column("detail", width=116 if move_catalog else 49)
        else:
            self.entries.configure(displaycolumns=("id", "name"))
        self.entries.heading("id", text="槽位" if move_catalog else "内部编号" if species_table else "编号")
        self.entries.column("id", width=66 if species_table else 52)
        self.search_caption.set("名称、#内部编号、图鉴号" if species_table
                                else "招式名、目录来源或 #槽位" if move_catalog else "名称或 #编号")
        self.search.set("")
        item = str(focus_id)
        if self.entries.exists(item):
            self.entries.selection_set(item)
            self.entries.see(item)
            self.select_record()
        self.update_state()
        return True

    def index(self, table):
        if table not in self.indexes:
            self.indexes[table] = index_records(self.project, table)
        return self.indexes[table]

    def jump_to_record(self, table, identifier):
        label = TABLE_LABELS.get(table, table)
        if self.table_choices.get(label) != table or identifier not in self.index(table):
            return False
        self.table_name.set(label)
        return self.select_table(focus_id=identifier)

    def open_learned_move(self, identifier):
        origin = self.active_table, self.record_id, self.learnsets.view()
        if self.jump_to_record("moves", identifier):
            self.move_origin = origin
            self.render_identity()

    def return_to_learnsets(self):
        table, identifier, view = self.move_origin
        if self.jump_to_record(table, identifier):
            self.notebook.select(self.learnsets)
            self.learnsets.show()
            self.learnsets.restore_view(view)

    def refresh_entries(self):
        self._selecting = True
        try:
            self.entries.delete(*self.entries.get_children())
            needle = self.search.get().strip().casefold()
            type_id = self.type_filter_ids.get(self.type_filter.get())
            species = (self.index("species") if self.active_table in SPECIES_TABLES
                       and "species" in self.project.adapter.tables else {})
            count = 0
            for record in self.records:
                details = species.get(record["id"], record)
                if type_id is not None and type_id not in details.get("types", (details.get("type"),)):
                    continue
                name = self.display_name(record)
                identifier = str(record["id"])
                national = str(details["national_dex"]) if details.get("national_dex") else None
                source = self.move_catalog_slot(record["id"]) if self.active_table in MOVE_CATALOGS else ""
                if needle.startswith("#"):
                    match = needle[1:].strip().lstrip("0") == identifier.lstrip("0") and len(needle) > 1
                elif needle.startswith("图鉴") and national is not None:
                    match = needle[2:].strip().lstrip("0") == national
                else:
                    match = needle in name.casefold() or needle in identifier or needle == national or needle in source
                if match:
                    detail = (TYPE_NAMES.get(record.get("type"), "—") if self.active_table == "moves"
                              else f"{int(national):04d}" if national is not None else source or "—")
                    self.entries.insert("", "end", iid=identifier, values=(identifier, name, detail),
                                        tags=("alternate",) if count % 2 else ())
                    count += 1
            total = len(self.records)
            filtered = needle or type_id is not None
            self.entry_count.set(f"{count:,} / {total:,} 条" if filtered else f"{total:,} 条" if self.active_table else "")
            if self.record_id is not None and self.entries.exists(str(self.record_id)):
                self.entries.selection_set(str(self.record_id))
        finally:
            self._selecting = False

    def display_name(self, record):
        if "name" in record:
            return self.named_record(self.active_table, record)
        related = "species" if self.active_table in SPECIES_TABLES else "moves" if self.active_table in MOVE_CATALOGS else None
        if related and related in self.project.adapter.tables:
            identifier = record.get("move", record["id"])
            row = self.index(related).get(identifier)
            return self.named_record(related, row) if row else f"目录未收录{TABLE_LABELS[related]}（编号 {identifier}）"
        if self.active_table == "dex" and "species" in self.project.adapter.tables:
            return self.dex_names().get(record["id"], "图鉴条目")
        return TABLE_LABELS.get(self.active_table, "条目")

    def named_record(self, table, record):
        name = record_name(table, record, ue55=self.verified_adapter)
        if table == "species" and self.verified_adapter:
            if "form_kinds" not in self.indexes:
                self.indexes["form_kinds"] = FormIndex(self.project.adapter, self.index(table)).kinds
            if kind := self.indexes["form_kinds"].get(record["id"]):
                return f"{name} · {kind}"
        return name

    @property
    def verified_adapter(self):
        return self.project is not None and getattr(self.project.adapter, "id", None) == UltimateEmerald55Adapter.id

    def record_reference(self, table, identifier):
        record = self.index(table).get(identifier) if table in self.project.adapter.tables else None
        label = TABLE_LABELS[table]
        if record is None:
            return f"目录未收录{label}（编号 {identifier}）"
        name = self.named_record(table, record)
        return f"{name}（{'内部编号' if table == 'species' else '编号'} {identifier}）"

    def move_catalog_slot(self, identifier):
        return catalog_slot_label(self.active_table.removesuffix("_moves"), identifier, ue55=self.verified_adapter)

    def dex_names(self):
        if "national_dex" not in self.indexes:
            names = {}
            for entry in self.index("species").values():
                if entry.get("national_dex") and entry.get("name"):
                    names.setdefault(entry["national_dex"], entry["name"])
            self.indexes["national_dex"] = names
        return self.indexes["national_dex"]

    def select_record(self):
        selected = self.entries.selection()
        if self._selecting or not selected or str(self.record_id) == selected[0]:
            return
        if not self._finish_form():
            if self.record_id is not None and self.entries.exists(str(self.record_id)):
                self.entries.selection_set(str(self.record_id))
            return
        self.record_id = int(selected[0])
        self.entries.selection_set(str(self.record_id))
        self.record = self.project.adapter.get_record(self.active_table, self.record_id)
        self.render_record()
        self.field_canvas.yview_moveto(0)
        self.update_state()

    def render_record(self):
        for child in self.form.winfo_children():
            child.destroy()
        self.fields.clear()
        self.structured_fields.clear()
        self.choice_fields.clear()
        self.original_text.clear()
        self.render_identity()
        self.configure_form_preview()
        if self.configure_learning_view():
            self.refresh_resources(preview=False)
            return
        if self.record is None:
            ttk.Label(self.form, text="在左侧选择一条记录开始查看和编辑。" if self.project
                      else "打开最新交付版、已有项目或标准 ROM。",
                      style="Muted.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=14)
        else:
            remaining = {key: value for key, value in self.record.items() if key != "id" and not key.startswith("_")}
            row = 0
            for title, keys in FIELD_GROUPS.get(self.active_table, ()):
                sections = [(key, remaining.pop(key)) for key in keys if key in remaining]
                if not sections:
                    continue
                heading = ttk.Frame(self.form)
                heading.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(12 if row else 2, 5))
                ttk.Label(heading, text=title, style="FieldGroup.TLabel").pack(side="left")
                ttk.Separator(heading).pack(side="left", fill="x", expand=True, padx=(12, 1))
                row += 1
                for key, value in sections:
                    self.render_field(key, value, row)
                    row += 1
            for key, value in remaining.items():
                self.render_field(key, value, row)
                row += 1
            self.bind_field_scroll(self.form)
        hints = {
            "species": "特性及携带道具可按名称搜索。升级、蛋招式、学习器和教学见「学习招式」。",
        }
        hint = hints.get(self.active_table, "")
        if self.active_table in MOVE_CATALOGS:
            hint = "全局目录由所有宝可梦共用。更换槽位的招式后，可使用该槽的宝可梦会学习新招式。"
        self.field_hint.set(hint if self.record is not None else "")
        self.refresh_resources(preview=self.notebook.select() == str(self.resource_tab))

    def configure_form_preview(self):
        if (self.active_table == "species" and self.record_id not in (None, 0, 412)
                and getattr(self.project.adapter, "id", None) == UltimateEmerald55Adapter.id):
            self.form_preview.set_record(self.project, self.record_id, self.index("species"))
            self.notebook.add(self.form_preview)
            if self.notebook.select() == str(self.form_preview):
                self.form_preview.show()
        else:
            self.form_preview.set_record()
            self.notebook.hide(self.form_preview)

    def configure_learning_view(self):
        table = self.active_table
        source = table if table in LEARNING_TABLES else None
        adapter = self.project.adapter if self.record is not None and (source or table == "species") else None
        self.learnsets.set_record(adapter, self.record_id if adapter is not None else None, source=source)
        if source:
            self.notebook.add(self.learnsets, text=TABLE_LABELS[source])
            self.notebook.select(self.learnsets)
            self.notebook.hide(self.edit_tab)
            self.learnsets.show()
            return True
        self.notebook.add(self.edit_tab)
        if supported_sources(adapter, self.record_id):
            self.notebook.add(self.learnsets, text="学习招式")
            if self.notebook.select() == str(self.learnsets):
                self.learnsets.show()
        else:
            self.notebook.hide(self.learnsets)
        return False

    def bind_field_scroll(self, frame):
        for widget in frame.winfo_children():
            if not isinstance(widget, ttk.Treeview):
                widget.bind("<MouseWheel>", self.scroll_fields, add="+")
            self.bind_field_scroll(widget)

    def render_identity(self):
        for container in (self.type_badges, self.record_links):
            for child in container.winfo_children():
                child.destroy()
        self.portrait.configure(image="")
        self.portrait_image = None
        self.portrait.grid_remove()
        if self.record is None:
            self.record_label.set("选择一条记录" if self.project else "打开一个工程")
            self.record_meta.set("")
            return
        table, identifier = self.active_table, self.record_id
        self.record_label.set(self.display_name(self.record))
        key = "内部编号" if table in SPECIES_TABLES else "全国图鉴" if table == "dex" else "编号"
        meta = f"{TABLE_LABELS.get(table, table)} · {key} {identifier}"
        links = []
        if table in SPECIES_TABLES and "species" in self.project.adapter.tables:
            summary = self.index("species").get(identifier, {})
            number = summary.get("national_dex")
            if number:
                meta += f" · 全国图鉴 {number:04d}"
            if table == "species":
                if number and "dex" in self.project.adapter.tables and number in self.index("dex"):
                    links.append(("图鉴", "dex", number))
                if "evolutions" in self.project.adapter.tables:
                    links.append(("进化", "evolutions", identifier))
            else:
                links.append(("宝可梦", "species", identifier))
            types = dict.fromkeys(self.record.get("types", summary.get("types", ())))
            labels = [identifier_label("species", "types", value) for value in types]
        elif table == "moves":
            labels = [identifier_label("moves", key, self.record[key]) for key in ("type", "category") if key in self.record]
        else:
            labels = []
            if table in MOVE_CATALOGS:
                meta = f"{self.move_catalog_slot(identifier)} · 原始槽位 {identifier:02d}"
                if move := self.record.get("move"):
                    meta += f" · 招式 #{move}"
                    links.append(("招式详情", "moves", move))
        self.record_meta.set(meta)
        for label in labels:
            tk.Label(self.type_badges, text=label, font=self.ui_font, padx=8, pady=2,
                     background=TYPE_COLORS.get(label, "#e8edf7"), foreground=INK).pack(side="left", padx=(0, 4))
        for label, target, record_id in links:
            action = lambda t=target, i=record_id: self.jump_to_record(t, i)
            self.add_record_link(label, action)
        if table == "moves" and self.move_origin is not None:
            self.add_record_link("返回学习招式", self.return_to_learnsets)
        if table in LEARNING_TABLES and self.record_id not in (0, 412):
            self.add_record_link("复制本表", self.copy_record)

    def add_record_link(self, label, action):
        ttk.Button(self.record_links, text=label, width=0,
                   command=lambda: self._run(action)).pack(side="left", padx=(6, 0))

    def render_field(self, key, value, row):
        table = self.active_table
        if table == "species" and key == "stats":
            editor = StatEditor(self.form, value, on_change=self.update_state)
            editor.grid(row=row, column=0, columnspan=2, sticky="ew", pady=3)
            self.structured_fields[key] = editor
            return
        if table == "evolutions" and key == "evolutions":
            from .gui_evolutions import EvolutionEditor
            methods = options_for(table, "method", [rule["method"] for rule in value])
            tables = self.project.adapter.tables
            editor = EvolutionEditor(self.form, value, species=self.catalog_options("species"),
                                     items=self.catalog_options("items") if "items" in tables else None,
                                     moves=self.catalog_options("moves") if "moves" in tables else None,
                                     species_id=self.record_id,
                                     methods=methods, on_change=self.update_state)
            editor.grid(row=row, column=0, columnspan=2, sticky="ew")
            self.structured_fields[key] = editor
            return
        label = field_label(table, self.record, key, value, ue55=self.verified_adapter)
        caption = ttk.Label(self.form, text=label, width=15, wraplength=140)
        caption.grid(row=row, column=0, sticky="nw", padx=(0, 10), pady=6)
        catalog = {"abilities": "abilities", "items": "items"}.get(key) if table == "species" else None
        if table in MOVE_CATALOGS and key == "move":
            catalog = "moves"
        if catalog and catalog in self.project.adapter.tables:
            self.render_choices(key, value, row, self.catalog_options(catalog), catalog=catalog)
            return
        if labels := options_for(table, key, value):
            self.render_choices(key, value, row, labels, numeric=key in ("gender_ratio", "target"))
            return
        multiline = isinstance(value, (list, dict)) or key == "description"
        has_explanation = self.verified_adapter and key in ("ev_yield", "effect", "flags", "hold_effect", "hold_param", "item_type")
        parent = ttk.Frame(self.form) if has_explanation else self.form
        widget = tk.Text(parent, height=4 if multiline else 1, width=28, wrap="word", undo=True,
                         bg="#f6f8fc", fg=INK, insertbackground=INK, font=self.ui_font,
                         padx=7, pady=5, relief="flat", borderwidth=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=ACCENT)
        widget.insert("1.0", format_value(value).replace("{换行}", "\n") if key == "description" else format_value(value))
        widget.edit_modified(False)
        if has_explanation:
            parent.grid(row=row, column=1, sticky="ew", pady=4)
            widget.pack(fill="x")
            note = self.add_field_note(parent, self.explain_field(key, value))
            note.pack(fill="x", pady=(3, 1))
            widget.bind("<<Modified>>", lambda event: self._field_modified(event, key, note))
        else:
            widget.grid(row=row, column=1, sticky="ew", pady=4)
            widget.bind("<<Modified>>", self._field_modified)
        self.fields[key] = widget
        self.original_text[key] = widget.get("1.0", "end-1c")

    def add_field_note(self, parent, text):
        note = ttk.Label(parent, text=text, style="Muted.TLabel", justify="left")
        note.bind("<Configure>", lambda event: note.configure(wraplength=max(120, event.width)))
        return note

    def explain_field(self, key, value):
        return explain_native_field(self.active_table, self.record, key, value, self.index)

    def catalog_options(self, table):
        if table not in self.choice_catalogs:
            self.choice_catalogs[table] = {f"{self.named_record(table, record)} [ID {identifier}]": identifier
                                           for identifier, record in self.index(table).items()}
        return self.choice_catalogs[table]

    def render_choices(self, key, value, row, labels, *, catalog=None, numeric=False):
        by_id = {identifier: label for label, identifier in labels.items()}
        frame = ttk.Frame(self.form)
        frame.columnconfigure(1, weight=1)
        frame.grid(row=row, column=1, sticky="ew", pady=4)
        self.choice_fields[key] = []
        slots = FIELD_SLOTS.get(key)
        values = value if isinstance(value, list) else [value]
        for index, identifier in enumerate(values):
            label = by_id.get(identifier, f"目录未收录{TABLE_LABELS.get(catalog, '条目')} [ID {identifier}]")
            variable = tk.StringVar(self, value=label)
            show_description = catalog in ("abilities", "items", "moves")
            description = tk.StringVar(self, value=self.catalog_description(catalog, identifier) if show_description else "")
            if slots:
                ttk.Label(frame, text=slots[index] if index < len(slots) else f"位置 {index + 1}").grid(
                    row=index * 2, column=0, sticky="w", padx=(0, 6))
            widget = ttk.Combobox(frame, textvariable=variable, values=list(labels), width=16,
                                  state="normal" if (catalog or numeric) else "readonly")
            if len(values) > 1 and not slots:
                frame.columnconfigure(index, weight=1)
                widget.grid(row=0, column=index, sticky="ew", padx=(0, 6))
            else:
                widget.grid(row=index * 2, column=1, sticky="ew")
            if catalog:
                widget.configure(postcommand=lambda box=widget, options=labels: self.reset_choices(box, options))
                widget.bind("<KeyRelease>", lambda event, options=labels: self.filter_choices(event.widget, options))
            choice = {"variable": variable, "widget": widget, "labels": labels,
                      "original": label, "identifier": identifier, "description": description, "numeric": numeric}
            self.choice_fields[key].append(choice)
            if show_description:
                note = self.add_field_note(frame, "")
                note.configure(textvariable=description)
                note.grid(row=index * 2 + 1, column=1, sticky="ew", pady=(2, 6))
            variable.trace_add("write", lambda *_args, selection=choice, source=catalog: self.choice_changed(selection, source))

    def reset_choices(self, widget, labels):
        if widget.get() in labels or not widget.get().strip():
            widget.configure(values=list(labels))
        else:
            self.filter_choices(widget, labels)

    def filter_choices(self, widget, labels):
        needle = widget.get().strip().casefold()
        number = needle.removeprefix("#").removeprefix("id ").removeprefix("编号").strip()
        if number.isascii() and number.isdecimal():
            number = number.lstrip("0") or "0"
            matches = [label for label, identifier in labels.items() if number == str(identifier)]
        else:
            matches = [label for label in labels if needle in label.casefold()]
        widget.configure(values=matches)

    def catalog_description(self, table, identifier):
        if identifier is None:
            return "输入名称或编号，从下拉列表选择。"
        key = table, identifier
        if key not in self.choice_descriptions:
            record = self.index(table).get(identifier)
            text = ""
            if record is not None:
                try:
                    text = self.project.adapter.get_record(table, identifier).get("description", "")
                except ValueError:
                    text = "当前条目的说明暂不可读取。"
            self.choice_descriptions[key] = text.replace("{换行}", "\n")
        return self.choice_descriptions[key]

    def choice_changed(self, choice, catalog):
        if catalog in ("abilities", "items", "moves"):
            identifier = choice["labels"].get(choice["variable"].get())
            choice["description"].set(self.catalog_description(catalog, identifier))
        self.update_state()

    def _field_modified(self, event, key=None, note=None):
        widget = event.widget
        if widget.edit_modified():
            widget.edit_modified(False)
            if note is not None:
                try:
                    value = parse_value(widget.get("1.0", "end-1c"), self.record[key])
                except ValueError:
                    note.configure(text="请输入十进制或 0x 十六进制整数。")
                else:
                    note.configure(text=self.explain_field(key, value))
            self.update_state()

    def save_record(self):
        if self.record is None:
            return
        fields = {}
        for key, widget in self.fields.items():
            text = widget.get("1.0", "end-1c")
            if text != self.original_text[key]:
                try:
                    fields[key] = parse_value(text, self.record[key])
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{FIELD_LABELS.get(key, key)}：{exc}") from exc
        for key, editor in self.structured_fields.items():
            if editor.changed():
                fields[key] = editor.value()
        for key, choices in self.choice_fields.items():
            if any(choice["variable"].get() != choice["original"] for choice in choices):
                selected = []
                for choice in choices:
                    text = choice["variable"].get()
                    if text == choice["original"]:
                        selected.append(choice["identifier"])
                    elif text in choice["labels"]:
                        selected.append(choice["labels"][text])
                    elif choice["numeric"]:
                        selected.append(parse_value(text, choice["identifier"]))
                    else:
                        raise ValueError(f"{FIELD_LABELS.get(key, key)}：请选择列表中的名称和 ID。当前输入为 {text}")
                fields[key] = selected if isinstance(self.record[key], list) else selected[0]
        learnset_changes = self.learnsets.changes()
        if fields or learnset_changes:
            table_label = TABLE_LABELS.get(self.active_table, self.active_table)
            with self.project.rom.transaction(f"编辑 {table_label} #{self.record_id}"):
                if fields:
                    self.project.adapter.update_record(self.active_table, self.record_id, fields)
                for table, values in learnset_changes.items():
                    self.project.adapter.update_record(table, self.record_id, values)
            self.refresh_data()
            self.status.set(f"已应用 {len(fields) + len(learnset_changes)} 项修改。可撤销，保存项目后保留修改。")
        self.update_state()

    def refresh_data(self):
        self.indexes.clear()
        self.choice_catalogs.clear()
        self.choice_descriptions.clear()
        if self.active_table:
            index = self.index(self.active_table)
            self.records = list(index.values())
            if self.record_id is not None and self.record_id not in index:
                self.record_id = None
                self.record = None
            self.refresh_entries()
            if self.record_id is not None:
                self.record = self.project.adapter.get_record(self.active_table, self.record_id)
        self.render_record()
        self.update_state()

    def copy_record(self):
        if self.record is None or not self._finish_form():
            return
        records = self.index(self.active_table)
        target = self.choose_record("复制当前数据表条目",
                                    f"将「{self.display_name(self.record)}」的{TABLE_LABELS[self.active_table]}字段复制到现有条目。\n"
                                    "将覆盖目标当前表的可编辑字段，可撤销。\n不复制精灵、叫声和关联表。")
        if target is None:
            return
        if target not in records:
            raise ValueError(f"编号 {target} 不在当前数据表中。")
        self.project.copy_record(self.active_table, self.record_id, target)
        self.record_id = target
        self.refresh_data()
        self.status.set(f"已复制到 {self.display_name(self.record)}（编号 {target}）。可撤销，保存项目后保留修改。")

    def choose_record(self, title, prompt, *, minimum=0, maximum=None):
        options = {f"{self.display_name(record)}（编号 {identifier}）": identifier
                   for identifier, record in self.index(self.active_table).items()
                   if identifier >= minimum and (maximum is None or identifier <= maximum)}
        return RecordPicker(self.root, title, prompt, options, self.reset_choices, self.filter_choices).result

    def show_reference_import(self):
        if not self._finish_form():
            return
        from .reference_data import load_reference_pack, prepare_reference
        table = self.active_table
        if table not in ("species", "moves", "abilities", "items"):
            raise ValueError("朱紫参考导入只适用于宝可梦、招式、特性和道具表。")
        pack = load_reference_pack()
        choices = {row["name"]: row["key"] for row in pack.get(table, [])}
        window = tk.Toplevel(self.root)
        window.title(f"朱紫{TABLE_LABELS[table]}参考导入")
        window.transient(self.root)
        ttk.Label(window, text="选择中文名称，查看当前工程里可定位或可导入的内容。").pack(anchor="w", padx=12, pady=10)
        selected = tk.StringVar(value=next(iter(choices), ""))
        selector = ttk.Combobox(window, textvariable=selected, values=list(choices), state="readonly", width=36)
        selector.pack(fill="x", padx=12)
        placeholder = tk.BooleanVar(value=False)
        if table == "items":
            ttk.Checkbutton(window, variable=placeholder,
                            text="确认占位导入：复用强制锻炼器模板，清空携带效果。").pack(anchor="w", padx=12, pady=(8, 0))
        details = tk.Text(window, width=72, height=12, wrap="word", state="disabled")
        details.pack(fill="both", expand=True, padx=12, pady=10)
        actions = ttk.Frame(window)
        actions.pack(anchor="e", padx=12, pady=(0, 12))
        ttk.Button(actions, text="取消", command=window.destroy).pack(side="left", padx=(0, 8))

        def submit():
            if self._run(lambda: self.import_reference_entry(table, choices[selected.get()], pack,
                                                            placeholder=placeholder.get())) is not None:
                window.destroy()

        button = ttk.Button(actions, text="导入参考数据", command=submit)
        button.pack(side="left")

        def preview(*args):
            supported = False
            try:
                key = choices[selected.get()]
                plan = prepare_reference(self.project.adapter, table, key, pack)
                supported = plan["can_import"] and not plan["needs_native"]
                if table == "items":
                    confirmed = placeholder.get()
                    manager = getattr(self.project, ADDITION_RULES[table]["manager"], None)
                    supported = confirmed and not plan["existing_ids"] and manager is not None and manager.can_add
                    status = ("占位道具将写入名称、说明和价格（道具编号 800），携带效果清零。"
                              if confirmed else "请先勾选占位导入确认：本条目没有对应的原生携带效果实现。")
                    notes = [status, f"用途：{plan['use']}",
                             "获取方式：资料未登记朱紫获取方式。本工程可通过内容蓝图设置野生宝可梦携带该道具。",
                             *plan.get("notes", [])[:3]]
                else:
                    existing = "、".join(self.record_reference(table, identifier) for identifier in plan["existing_ids"])
                    if plan.get("action") == "reuse":
                        status = f"定位现有条目：{existing}。"
                    elif plan["existing_ids"]:
                        status = f"已有同名条目：{existing}。请选择现有条目。"
                    elif plan.get("slot_occupied"):
                        status = "新物种编号 1200 已被本项目占用；请先撤销现有新增，或用统一配置修改现有记录。"
                    elif supported:
                        manager = getattr(self.project, ADDITION_RULES[table]["manager"], None)
                        supported = manager is not None and manager.can_add
                        status = "支持导入，需要足够的已核实且授权空间。" if supported else "已核实的新增槽位当前不可用。"
                    else:
                        status = "暂不支持导入：尚需确认原生效果；名称和数值不能代替效果实现。"
                    notes = [status, *plan.get("notes", [])[:3]]
                    if plan.get("effect_description"):
                        notes.insert(1, f"效果描述：{plan['effect_description']}")
                    if table == "abilities" and plan.get("rule"):
                        notes.insert(1, f"规则：{plan['rule']}")
                if table == "species":
                    evolution = plan["evolution"]
                    notes.insert(1, "图像、图标、叫声和图鉴使用模板占位，本包不含官方素材。")
                    labels = {"none": "无参考条件", "deferred": "暂仅供参考", "resolved": "已匹配目标", "resolved_explicit": "已指定目标"}
                    notes.insert(2, f"进化条件 · {labels.get(evolution['status'], '待核对')}\n{evolution['reason']}")
                    if template := evolution.get("native_row_template"):
                        target = (self.record_reference("species", evolution["rows"][0]["target"])
                                  if evolution["rows"] else "待指定现有宝可梦")
                        notes.insert(3, f"等级进化 · {template['parameter']} 级 → {target}")
                elif key == "aqua_cutter":
                    notes.insert(1, "水波刀支持高要害、非接触和锋锐 1.5 倍；动画使用劈开占位。")
                elif key == "earth_eater":
                    notes.insert(1, "土食使用真实原生效果：使地面属性招式无效并回复最大体力的 1/4。")
                text = "\n\n".join(notes).replace(
                    "Reference move mechanics require a reviewed target-engine mapping before import.",
                    "导入前需要核实该招式在当前引擎中对应的执行逻辑。")
            except (ValueError, KeyError) as exc:
                supported = False
                text = f"当前项目暂不支持：{exc}"
            details.configure(state="normal")
            details.delete("1.0", "end")
            details.insert("1.0", text)
            details.configure(state="disabled")
            button.configure(state="normal" if supported else "disabled")

        selected.trace_add("write", preview)
        if table == "items":
            placeholder.trace_add("write", preview)
        preview()
        window.grab_set()
        return window

    def import_reference_entry(self, table, key, pack, *, placeholder=False):
        from .reference_data import import_reference
        result = import_reference(self.project, table, key, pack, placeholder=placeholder)
        identifier = result["id"] if isinstance(result, dict) else result
        self.active_table = table
        self.table_name.set(next(title for title, name in self.table_choices.items() if name == table))
        self.record_id = identifier
        self.search.set("")
        self.refresh_data()
        self.status.set(f"已{'导入' if isinstance(result, dict) else '定位现有条目'}：{self.record_reference(table, identifier)}。")
        return identifier

    def new_entry(self, table):
        if not self._finish_form():
            return
        rule = ADDITION_RULES[table]
        label = TABLE_LABELS[table]
        manager = getattr(self.project, rule["manager"], None)
        if manager is None or not manager.can_add:
            raise ValueError(f"当前项目没有可用的已核实新增{label}槽位；ID {rule['id']} 可能已使用或数据不一致。")
        window = tk.Toplevel(self.root)
        window.title(f"新增真实{label} ID {rule['id']}")
        window.transient(self.root)
        window.columnconfigure(1, weight=1)
        ttk.Label(window, text=f"新增独立{label} ID：{rule['id']}\n{rule['inherit']}\n{rule['space']}\n此窗口不授权空间，请先通过 CLI approve-free 登记已核实的范围。", wraplength=560).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=12)
        name = tk.StringVar(value=rule.get("name", ""))
        ttk.Label(window, text=f"{label}名称").grid(row=1, column=0, sticky="w", padx=12)
        entry = ttk.Entry(window, textvariable=name, width=42)
        entry.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=6)
        description = None
        if table != "species":
            ttk.Label(window, text=f"{label}说明\n留空继承模板").grid(row=2, column=0, sticky="nw", padx=12, pady=6)
            description = tk.Text(window, width=54, height=5, wrap="word")
            description.grid(row=2, column=1, sticky="ew", padx=(0, 12), pady=6)
            description.insert("1.0", rule.get("description", ""))
        actions = ttk.Frame(window)
        actions.grid(row=3, column=0, columnspan=2, sticky="e", padx=12, pady=12)

        def submit():
            if self._run(lambda: self.add_entry(table, name.get(), description.get("1.0", "end-1c") if description is not None else "")) is not None:
                window.destroy()

        ttk.Button(actions, text="取消", command=window.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text=f"新增 ID {rule['id']}", command=submit).pack(side="left")
        window.grab_set()
        entry.focus_set()
        return window

    def add_entry(self, table, name, description=""):
        rule = ADDITION_RULES[table]
        label = TABLE_LABELS[table]
        if not name.strip():
            raise ValueError(f"请填写新{label}名称。")
        manager = getattr(self.project, rule["manager"], None)
        if manager is None or not manager.can_add:
            raise ValueError(f"已核实的新增{label} ID {rule['id']} 不可用，未写入数据。")
        fields = {"name": name.strip()}
        if description:
            fields["description"] = description
        try:
            if table == "items":
                record = self.project.add_item(181, fields)
            elif table == "moves":
                record = self.project.add_move(1, fields)
            elif table == "abilities":
                record = self.project.add_ability(fields)
            else:
                record = self.project.add_species(fields)
        except ValueError as exc:
            detail = str(exc)
            space_related = any(key in detail for key in
                                ("approved free space", "空间", "allocation", "Allocation"))
            hint = ("请确认名称与说明符合 ROM 编码，并登记足够的已核实空间。"
                    if space_related else
                    "这是引擎一致性校验失败，不是名称或空间不足；请查看上方原始错误。"
                    "若项目已有其他改动，可先撤销后重试。")
            raise ValueError(f"新增{label}失败：{detail}\n{hint}{rule['space']}") from exc
        identifier = record["id"]
        self.active_table = table
        self.table_name.set(next(title for title, name in self.table_choices.items() if name == table))
        self.record_id = identifier
        self.search.set("")
        self.refresh_data()
        self.status.set(f"已新增独立{label} ID {identifier}；{rule['inherit']}可撤销。保存项目以保留修改。")
        return identifier

    def _save_project(self):
        self.project.save()
        self.saved_stamp = self._stamp()
        self.saved_working_sha256 = hashlib.sha256(self.project.rom.data).hexdigest()
        self.status.set(f"项目已保存：{self.directory}")
        self.update_state()

    def save_project(self):
        if self._finish_form():
            self._save_project()

    def build(self):
        if not self._finish_form():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="构建到新 ROM 文件", defaultextension=".gba", filetypes=[("GBA ROM", "*.gba")])
        if path:
            output = self.project.build(path)
            self.saved_stamp = self._stamp()
            self.saved_working_sha256 = hashlib.sha256(self.project.rom.data).hexdigest()
            self.last_built_rom = Path(output)
            self.status.set(f"ROM 已构建：{output}")
            self.update_state()

    def undo(self):
        if self._finish_form():
            label = self.project.rom.undo()
            self.refresh_data()
            self.status.set(f"已撤销：{label}")

    def redo(self):
        if self._finish_form():
            label = self.project.rom.redo()
            self.refresh_data()
            self.status.set(f"已重做：{label}")

    def export_table(self):
        if not self._finish_form():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="导出数据表", initialfile=f"{self.active_table}.json", defaultextension=".json", filetypes=[("JSON", "*.json"), ("CSV", "*.csv")])
        if path:
            self.project.export_table(self.active_table, path)
            self.status.set(f"已导出：{path}")

    def import_table(self):
        if not self._finish_form():
            return
        path = filedialog.askopenfilename(parent=self.root, title="导入到当前数据表", filetypes=[("JSON / CSV", "*.json *.csv")])
        if path:
            with self.project.rom.transaction(f"导入 {self.active_table}"):
                count = self.project.import_table(self.active_table, path)
            self.refresh_data()
            self.status.set(f"已导入 {count} 条记录；可撤销。")

    def create_patch(self):
        if not self._finish_form():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="相对于原始 ROM 生成补丁", defaultextension=".bps", filetypes=[("BPS（含源文件校验）", "*.bps"), ("IPS", "*.ips")])
        if path:
            self.project.create_patch(path, format=Path(path).suffix.lstrip(".").lower())
            self.status.set(f"补丁已生成：{path}")

    def apply_patch(self):
        if not self._finish_form():
            return
        path = filedialog.askopenfilename(parent=self.root, title="将补丁应用到项目副本", filetypes=[("BPS / IPS", "*.bps *.ips")])
        if path:
            self.project.apply_patch(path)
            self.refresh_data()
            self.status.set("补丁已应用；可撤销。")

    def validate(self):
        if not self._finish_form():
            return
        issues = self.project.validate()
        window = tk.Toplevel(self.root)
        window.title("数据校验")
        window.geometry("760x430")
        text = tk.Text(window, wrap="word", padx=12, pady=12)
        text.pack(fill="both", expand=True)
        severity = {"error": "错误", "warning": "警告", "info": "提示"}
        text.insert("1.0", "\n\n".join(f"[{severity.get(issue['severity'], issue['severity'])}] {issue['message']}"
                                        for issue in issues) or "校验通过，未发现数据错误。")
        text.configure(state="disabled")
        self.status.set(f"校验完成：{len(issues)} 条问题。")

    def refresh_resources(self, *, preview=True):
        self.resources = []
        self.resource_error = ""
        if self.project and self.active_table == "species" and self.record_id is not None:
            try:
                self.resources = self.project.resources.list_resources(self.record_id)
            except ValueError as exc:
                self.resource_error = f"该条目的资源暂不可操作：\n{exc}"
        self.resource_kinds = {RESOURCE_NAMES.get(item["kind"], item["kind"]): item["kind"] for item in self.resources}
        self.resource_box.configure(values=list(self.resource_kinds), state="readonly" if self.resources else "disabled")
        if self.resource_kind.get() not in self.resource_kinds:
            self.resource_kind.set(next(iter(self.resource_kinds), ""))
        if self.resources or self.resource_error:
            self.notebook.add(self.resource_tab)
        else:
            self.notebook.hide(self.resource_tab)
        if preview:
            self.show_resource()
        else:
            self.resource_preview.delete("all")
            self.resource_image = None
        if "icon" in self.resource_kinds.values() and self.record and "types" in self.record:
            try:
                png = self.project.resources.preview_image(self.record_id, "icon")
                self.portrait_image = tk.PhotoImage(master=self, data=base64.b64encode(png)).zoom(2, 2)
            except (ValueError, tk.TclError):
                self.portrait_image = None
            if self.portrait_image is not None:
                self.portrait.configure(image=self.portrait_image)
                self.portrait.grid()
        self.refresh_cry()

    def refresh_cry(self):
        self.cry_info = None
        detail = "选中宝可梦后可查看实际叫声映射。"
        manager = getattr(self.project, "cries", None) if self.project else None
        available = manager is not None and self.active_table == "species" and self.record_id is not None
        if available:
            self.notebook.add(self.cry_tab)
            try:
                self.cry_info = manager.read(self.record_id, self.cry_reverse.get())
                detail = cry_details(self.cry_info, lambda identifier: self.record_reference("species", identifier))
                if not self.cry_info.get("editable", False):
                    detail += "\n\n此条目为保留物种或共用原生叫声槽，无法单独替换。"
            except ValueError as error:
                detail = str(error)
        else:
            self.notebook.hide(self.cry_tab)
        self.cry_details.configure(state="normal")
        self.cry_details.delete("1.0", "end")
        self.cry_details.insert("1.0", detail)
        self.cry_details.configure(state="disabled")
        self.update_state()

    def export_cry(self):
        if not self._finish_form() or self.cry_info is None:
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="导出叫声原始采样", initialfile=f"{self.record_id}_cry.wav",
                                          defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if path:
            self.project.cries.export_wav(self.record_id, path, self.cry_reverse.get())
            self.status.set(f"叫声已导出：{path}")

    def copy_cry(self):
        if not self._finish_form() or self.cry_info is None:
            return
        target = self.record_reference("species", self.record_id)
        source = self.choose_record("替换叫声", f"选择叫声来源，将用于{target}。可撤销，共用叫声的其他宝可梦仍使用原采样。",
                                    minimum=1, maximum=self.project.adapter.species_count - 1)
        if source is not None:
            self.project.cries.copy_cry(source, self.record_id)
            self.refresh_data()
            self.status.set(f"{target}已使用{self.record_reference('species', source)}的叫声。可撤销。")

    def copy_resource(self):
        if not self._finish_form():
            return
        label = self.resource_kind.get()
        kind = self.resource_kinds.get(label)
        if kind is None:
            return
        target = self.record_reference("species", self.record_id)
        source = self.choose_record("复用当前资源", f"选择{label}的来源宝可梦，将用于{target}。需要相同帧容量，可撤销。",
                                    minimum=1, maximum=self.project.adapter.species_count - 2)
        if source is not None:
            self.project.resources.copy_resource(source, self.record_id, kind)
            self.refresh_data()
            self.status.set("当前资源已复用；调色板可独立复用，后续修改共享资源会检查写时复制。")

    def show_analysis(self):
        if self.project is None or not self._finish_form():
            return
        from .analysis import analyze_expansion
        from .gui_dev_tools import report_preview
        self.status.set("正在扫描引用和候选区域……")
        self.root.update_idletasks()
        report = analyze_expansion(self.project.rom, self.project.adapter)
        for table in report["tables"]:
            name = table["name"]
            table["name"] = TABLE_LABELS.get(name, RESOURCE_NAMES.get(name, name))
        report["limitations"] = ["匹配的字节可能只是巧合。扫描未覆盖计算得出的地址或指向表中间的引用。",
                                 "扩容仍需核实所有引擎计数限制、关联表、动画和玩法引用。",
                                 "表范围与 FF 候选区域只用于分析。迁移数据、增加编号或修改引擎需要另外核实。"]
        candidates = self.project.free_candidates()
        window = tk.Toplevel(self.root)
        window.title("只读开发分析")
        window.geometry("900x600")
        pages = ttk.Notebook(window)
        pages.pack(fill="both", expand=True)
        for title, value in (("表和引用", report), ("FF 候选区域（未授权）", candidates)):
            page = ttk.Frame(pages)
            page.columnconfigure(0, weight=1)
            page.rowconfigure(0, weight=1)
            pages.add(page, text=title)
            text = tk.Text(page, wrap="none")
            text.grid(row=0, column=0, sticky="nsew")
            scroll = ttk.Scrollbar(page, orient="vertical", command=text.yview)
            scroll.grid(row=0, column=1, sticky="ns")
            text.configure(yscrollcommand=scroll.set)
            text.insert("1.0", report_preview(value))
            text.configure(state="disabled")
        ttk.Label(window, text="字节匹配和 FF 区域均不构成安全扩容或可写证明；此窗口不修改 ROM。", wraplength=850).pack(pady=8)
        self.status.set(f"分析完成：{len(report['tables'])} 张表，{len(candidates)} 个未授权候选区。")

    def show_capacity(self):
        """Show the ROM-measured ceilings and grow all four categories atomically."""
        if self.project is None or not self._finish_form():
            return
        from . import capacity
        report = capacity.report(self.project)
        state, limits = report["new_id_counts"], report["max_new_ids"]
        order = ("species", "moves", "abilities", "items")
        labels = TABLE_LABELS
        window = tk.Toplevel(self.root)
        window.title("容量扩容 · 原生上限与受控扩展")
        window.geometry("760x520")
        window.transient(self.root)
        header = ttk.Frame(window, padding=10)
        header.pack(fill="x")
        current = "  ".join(f"{labels[k]} {report['source_counts'][k]}→{report['total_counts'][k]}" for k in order)
        ttk.Label(header, text=f"当前条目总数：{current}", wraplength=720,
                  justify="left").pack(anchor="w")
        ttk.Label(header, text="扩容受版本上限和可分配连续空间限制。未通过项目校验会撤销本次扩容。",
                  wraplength=720, justify="left").pack(anchor="w", pady=(4, 0))
        form = ttk.LabelFrame(window, text="目标新增槽位数", padding=10)
        form.pack(fill="both", expand=True, padx=10, pady=8)
        form.columnconfigure(1, weight=1)
        form.columnconfigure(2, weight=4)
        variables = {}
        for row, name in enumerate(order):
            ttk.Label(form, text=f"{labels[name]}  当前 {state[name]} / 上限 {limits[name]} · 起始编号 {report['first_ids'][name]}").grid(
                row=row * 2, column=0, columnspan=3, sticky="w", pady=(4, 0))
            if state[name] < limits[name]:
                variables[name] = tk.StringVar(value=str(state[name]))
                ttk.Spinbox(form, from_=state[name], to=limits[name], width=8,
                            textvariable=variables[name]).grid(row=row * 2 + 1, column=0, sticky="w", padx=(0, 8))
            else:
                ttk.Label(form, text="已达扩容上限", style="Muted.TLabel").grid(
                    row=row * 2 + 1, column=0, sticky="w", padx=(0, 8))
            ttk.Label(form, text=report["max_reasons"][name], wraplength=560,
                     justify="left").grid(row=row * 2 + 1, column=1, columnspan=2, sticky="w")
        ttk.Label(window, wraplength=720, justify="left", text=(
            "新增特性槽提供名称和说明。新增招式槽沿用已核实的原生效果模板。"
            "此操作的结果按 ROM 字节校验。")).pack(fill="x", padx=10, pady=(0, 6))

        def submit():
            def action():
                requested = {name: int(variable.get().strip() or 0) for name, variable in variables.items()}
                plan = {name: target for name, target in requested.items() if target}
                result = capacity.apply(self.project, plan)
                self._save_project()
                self.refresh_data()
                self.status.set("容量已扩容：" + "  ".join(
                    f"{labels[k]}={result['after'][k]}" for k in order))
                window.destroy()
            self._run(action)

        actions = ttk.Frame(window, padding=10)
        actions.pack(fill="x")
        ttk.Button(actions, text="关闭", command=window.destroy).pack(side="left")
        if variables:
            ttk.Label(actions, text="留空或填 0 保持当前容量。", style="Muted.TLabel").pack(side="left", padx=10)
            apply = ttk.Button(actions, text="应用扩容", style="Primary.TButton", command=submit)
            apply.pack(side="right")

            def update_apply(*_):
                changed = any(var.get().strip() not in ("", "0", str(state[name]))
                              for name, var in variables.items())
                apply.configure(state="normal" if changed else "disabled")

            for variable in variables.values():
                variable.trace_add("write", update_apply)
            update_apply()

    def show_gen9(self):
        """Browse the bundled ninth-generation pack and import a selection."""
        if self.project is None or not self._finish_form():
            return
        from . import gen9
        pack = gen9.load_pack()
        summary = gen9.summary(pack)
        labels = TABLE_LABELS
        order = ("species", "moves", "abilities", "items")
        states = {"writable": "支持导入部分资料", "catalog": "仅供查阅", "inert": "仅名称与说明", "placeholder": "可占位导入"}
        works = {"base": "朱／紫", "dlc1": "碧之假面", "dlc2": "蓝之圆盘", "champions": "冠军赛"}
        state = gen9.current_counts(self.project.rom)
        window = tk.Toplevel(self.root)
        window.title("第九世代内容 · 朱/紫 · 零之秘宝")
        window.geometry("880x640")
        window.transient(self.root)
        header = ttk.Frame(window, padding=10)
        header.pack(fill="x")
        covered = "  ".join(f"{labels[k]} {summary['counts'][k]}" for k in order)
        ttk.Label(header, wraplength=840, justify="left",
                  text=f"{covered}，形态 {summary['forms']} 项、"
                       f"超级进化 {summary['mega']} 项、变更 {summary['changes']} 项。").pack(anchor="w")
        ttk.Label(header, wraplength=840, justify="left", text=(
            f"当前工程新增槽位：{'  '.join(f'{labels[k]} {state[k]}/{gen9.MAX_NEW_IDS[k]}' for k in order)}。"
            "批量导入只写入预检通过的字段。已有条目可在主窗口编辑。"),
                  ).pack(anchor="w", pady=(4, 0))
        pages = ttk.Notebook(window)
        pages.pack(fill="both", expand=True, padx=10, pady=(4, 0))
        trees = {}
        for kind in order:
            page = ttk.Frame(pages)
            page.columnconfigure(0, weight=1)
            page.rowconfigure(0, weight=1)
            pages.add(page, text=f"{labels[kind]} {len(pack[kind])}")
            tree = ttk.Treeview(page, columns=("id", "name", "status", "work"),
                                show="headings", selectmode="extended")
            for column, title, width in (("id", "全国图鉴" if kind == "species" else "参考编号", 115), ("name", "名称", 230),
                                         ("status", "资料状态", 145), ("work", "来源作品", 100)):
                tree.heading(column, text=title)
                tree.column(column, width=width, stretch=column == "name")
            for row in sorted(pack[kind], key=lambda item: str(item.get("national_dex") or item["key"])):
                tree.insert("", "end", iid=row["key"], values=(
                    row.get("national_dex") or row.get("source_enum_id") or row.get("record_id") or "—", row["name"],
                    states.get(row.get("status"), "待核对"), works.get(row.get("work"), "相关资料")))
            tree.grid(row=0, column=0, sticky="nsew")
            scroll = ttk.Scrollbar(page, orient="vertical", command=tree.yview)
            scroll.grid(row=0, column=1, sticky="ns")
            tree.configure(yscrollcommand=scroll.set)
            trees[kind] = tree

        hint = tk.StringVar(value="选择一个或多个条目后先预检，再导入；导入在单个可撤销事务内完成。")
        def selection():
            return {kind: list(tree.selection()) for kind, tree in trees.items() if tree.selection()}
        def preflight():
            chosen = selection()
            if not chosen:
                messagebox.showinfo("第九世代内容", "请先在任一标签页选择条目。", parent=window)
                return None
            report = gen9.plan(self.project, chosen, pack)
            if not report["capacity_ok"]:
                detail = "；".join(f"{labels[k]} 需 {v['needed']} 个，仅剩 {v['remaining']} 个"
                                   for k, v in report["overflow"].items())
                raise ValueError(f"超出已验证容量上限（可用“容量扩容”先扩展）：{detail}")
            refused = [row for row in report["entries"] if row["action"] == "refuse"]
            added = [row for row in report["entries"] if row["action"] == "add"]
            exists = [row for row in report["entries"] if row["action"] == "exists"]
            hint.set(f"预检：可导入 {len(added)} 项，已存在 {len(exists)} 项，拒绝 {len(refused)} 项。")
            if refused:
                detail = tk.Toplevel(window)
                detail.title("预检拒绝项")
                detail.geometry("720x360")
                text = tk.Text(detail, wrap="word")
                text.pack(fill="both", expand=True)
                text.insert("1.0", "\n".join(f"{labels[row['kind']]} · {row['name']}：{row['reason']}"
                                             for row in refused))
                text.configure(state="disabled")
            return report
        def apply():
            report = preflight()
            if report is None:
                return
            refused = [row for row in report["entries"] if row["action"] == "refuse"]
            if refused and not messagebox.askyesno(
                    "跳过被拒绝的条目",
                    f"{len(refused)} 项无法写入（原因见预检窗口）。\n是否跳过它们，导入其余条目？",
                    parent=window):
                return
            chosen = selection()
            result = gen9.apply(self.project, chosen, pack, skip_refused=bool(refused))
            self._save_project()
            self.refresh_data()
            window.destroy()
            added = sum(1 for row in result["entries"] if row["action"] == "add")
            self.status.set(f"第九世代内容已导入 {added} 项，跳过 {len(result['refused'])} 项。")

        actions = ttk.Frame(window, padding=10)
        actions.pack(fill="x")
        ttk.Label(actions, textvariable=hint, wraplength=520, justify="left").pack(side="left")
        ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
        ttk.Button(actions, text="导入所选", command=lambda: self._run(apply)).pack(side="right", padx=6)
        ttk.Button(actions, text="预检", command=lambda: self._run(preflight)).pack(side="right")

    def show_resource(self):
        kind = self.resource_kinds.get(self.resource_kind.get())
        item = next((item for item in self.resources if item["kind"] == kind), None)
        self.resource_preview.delete("all")
        self.resource_image = None
        self.resource_preview_hint.set("")
        artwork = item is not None and item["kind"] in ("front_sprite", "back_sprite", "icon") and item.get("editable", True)
        self.resource_zoom_box.configure(state="readonly" if artwork else "disabled")
        can_preview_shiny = artwork and item["kind"] != "icon"
        self.resource_shiny_box.configure(state="normal" if can_preview_shiny else "disabled")
        for widget, visible in ((self.zoom_label, artwork), (self.resource_zoom_box, artwork),
                                (self.resource_shiny_box, can_preview_shiny)):
            if visible:
                widget.grid()
            else:
                widget.grid_remove()
        preview_text = "选择精灵图或图标以预览。"
        if artwork:
            try:
                data = self.project.resources.preview_image(self.record_id, item["kind"], shiny=self.resource_shiny.get() and item["kind"] != "icon")
                image = tk.PhotoImage(master=self.root, data=base64.b64encode(data).decode("ascii"), format="png")
                self.resource_preview_hint.set(f"{image.width()} × {image.height()} 像素 · 全部帧")
                zoom = int(self.resource_zoom.get())
                self.resource_image = image.zoom(zoom, zoom) if zoom != 1 else image
                self.resource_preview.create_image(0, 0, image=self.resource_image, anchor="nw")
            except (ValueError, tk.TclError) as exc:
                preview_text = f"预览失败：{exc}"
        if self.resource_image is None:
            self.resource_preview.create_text(12, 12, text=preview_text, anchor="nw", width=250)
        self.resource_preview.configure(scrollregion=self.resource_preview.bbox("all"))
        self.resource_preview.xview_moveto(0)
        self.resource_preview.yview_moveto(0)
        self.resource_info.configure(state="normal")
        self.resource_info.delete("1.0", "end")
        self.resource_info.insert("1.0", resource_details(item) if item else self.resource_error or "选择一项资源查看详情。")
        if item:
            self.resource_info.insert("end", "\n\n正面 / 背面精灵的 PNG / BMP 导入会同步普通调色板；图片导出也使用普通调色板。异色切换仅影响预览。图标保留原调色板。\n.bin 使用解压后的 GBA 资源，.lz 使用 LZ10 数据。\n共享引用及容量限制由资源校验器检查。")
        self.resource_info.configure(state="disabled")
        self.update_state()

    def export_resource(self):
        if not self._finish_form():
            return
        kind = self.resource_kinds.get(self.resource_kind.get())
        if kind is None:
            return
        extension = ".png" if "sprite" in kind or kind == "icon" else ".bin"
        path = filedialog.asksaveasfilename(parent=self.root, title="导出资源（图片使用普通调色板）", initialfile=f"{self.record_id}_{kind}{extension}", defaultextension=extension, filetypes=[("PNG 图片", "*.png"), ("BMP 图片", "*.bmp"), ("二进制资源", "*.bin"), ("LZ10 压缩资源", "*.lz"), ("所有文件", "*.*")])
        if path:
            self.project.resources.export_resource(self.record_id, kind, path)
            self.status.set(f"资源已导出：{path}")

    def import_resource(self):
        if not self._finish_form():
            return
        kind = self.resource_kinds.get(self.resource_kind.get())
        if kind is None:
            return
        path = filedialog.askopenfilename(parent=self.root, title="导入当前资源", filetypes=[("资源文件", "*.png *.bmp *.bin *.lz"), ("PNG 图片", "*.png"), ("BMP 图片", "*.bmp"), ("二进制 / LZ10", "*.bin *.lz"), ("所有文件", "*.*")])
        if path:
            with self.project.rom.transaction(f"导入资源 #{self.record_id} {kind}"):
                self.project.resources.import_resource(self.record_id, kind, path)
            self.refresh_data()
            self.status.set("资源已导入；可撤销。")

    def show_development_tools(self):
        from .gui_blueprint import show_blueprint
        from .gui_dev_tools import DevelopmentTools
        from .rom_profiles import BASELINE_BACKUP, ROOT

        window = self.development_window
        if window is not None and window.winfo_exists():
            window.lift()
            return window
        directory = self.directory.resolve() if self.directory is not None else None
        baseline = directory / "base.gba" if directory is not None else BASELINE_BACKUP
        core = ROOT / "artifacts" / "emulator" / "mgba_libretro.dll"
        context = {
            "project": str(directory) if directory is not None else "",
            "baseline": str(baseline) if baseline.is_file() else "",
            "working_sha256": self.saved_working_sha256,
            "rom": str(self.last_built_rom) if self.last_built_rom is not None else "",
            "core": str(core) if core.is_file() else "",
        }
        blueprint = None
        if self.project is not None:
            blueprint = lambda: self._run(lambda: show_blueprint(self, parent=self.development_window))
        self.development_window = DevelopmentTools(self.root, context, blueprint=blueprint)
        return self.development_window

    def show_help(self):
        messagebox.showinfo(
            "使用说明",
            "打开\n「打开最新交付版」加载当前发布工程。也可以打开配套工程、标准交付 ROM，"
            "或使用已验证的原版 ROM 创建工程。\n\n"
            "编辑\n用 Ctrl+F 搜索名称、#内部编号或图鉴号。宝可梦页可编辑种族值和属性，"
            "在「学习招式」查全部来源，也可从左栏直接打开升级、蛋招式、学习器或教学。"
            "点「可学／未开放」或按空格切换学习状态。双击招式查看详情。应用修改后可以撤销。\n\n"
            "保存\nCtrl+S 保存项目。点「构建 ROM」输出新的 .gba 与校验报告。"
            "Ctrl+Shift+O 打开最新交付版。\n\n"
            "开发工具\n可在当前工程中预检和应用内容蓝图，也可运行 ROM 审计、验证、模拟器检查和装配导入。\n\n"
            "更多\n集中提供表格导入导出、补丁、校验、容量扩容和资料导入。",
            parent=self.root,
        )

    def close(self):
        window = self.development_window
        if window is not None and window.winfo_exists():
            active = self.root.grab_current()
            if active is not None and active != window:
                active.lift()
                return
            if not window.close():
                return
        if self._leave_project():
            self.root.destroy()


def main(directory=None, *, latest=True, rom=None, tools=False):
    root = tk.Tk()
    editor = Editor(root)
    root.update_idletasks()
    def startup():
        if directory is not None:
            editor._run(lambda: editor.load_project(editor._open_project(directory), directory))
        elif rom is not None:
            editor._run(lambda: editor.open_rom(rom))
        elif latest:
            editor._run(editor.open_latest)
        if tools:
            editor._run(editor.show_development_tools)

    root.after_idle(startup)
    root.mainloop()


if __name__ == "__main__":
    main()
