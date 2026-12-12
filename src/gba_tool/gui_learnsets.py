"""Browse and stage changes to a species' native learning tables."""

from copy import deepcopy
from dataclasses import dataclass
import struct
import tkinter as tk
from tkinter import messagebox, ttk

from .adapters import EGG_MOVE_LIMIT, UltimateEmerald55Adapter
from .gui_choices import identifier_label
from .gui_tutor_extensions import read_extensions
from .rom import RomError
from .web_learnsets import (
    ALL_COMPATIBILITIES, ALL_SOURCES, AVAILABLE, BASE_FORM, CATALOGS, EDITABLE_SOURCES,
    FIELDS, SOURCES, UNAVAILABLE, LearnRow, catalog_slot_label, learn_rows, move_label,
    move_matches, supported_sources,
)


@dataclass(frozen=True)
class LearnsetView:
    query: str
    source: str
    compatibility: str
    form: str
    selected: str | None
    scroll: float


class LearnsetPanel(ttk.Frame):
    """Keep pending edits separate from the adapter until the editor applies them."""

    def __init__(self, parent, *, on_change, run, on_apply, open_move=None):
        super().__init__(parent, padding=12)
        self.on_change, self.run, self.on_apply, self.open_move = on_change, run, on_apply, open_move
        self.adapter = None
        self.species_id = None
        self.locked_source = None
        self.sources = ()
        self.original = None
        self.draft = {}
        self.catalog = {}
        self.moves = {}
        self.visible_rows = {}
        self.extension_image = None
        self.reminders = {}
        self.form_data = {}
        self.forms = {}
        self.extension_error = False
        self.saved_view = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        filters = ttk.Frame(self)
        filters.grid(row=0, column=0, sticky="ew", pady=(0, 7))
        filters.columnconfigure(3, weight=1)
        self.source = tk.StringVar(self, value=ALL_SOURCES)
        self.source_box = ttk.Combobox(filters, textvariable=self.source, width=9, state="readonly")
        self.source_box.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.source_box.bind("<<ComboboxSelected>>", lambda _event: self.change_source())
        ttk.Label(filters, text="招式名称或编号", style="Muted.TLabel").grid(row=0, column=2, sticky="e", padx=(0, 6))
        self.query = tk.StringVar(self)
        self.search = ttk.Entry(filters, textvariable=self.query, width=14)
        self.search.grid(row=0, column=3, sticky="ew")
        self.query.trace_add("write", lambda *_: self.refresh())
        self.compatibility = tk.StringVar(self, value=AVAILABLE)
        self.compatibility_filter = ttk.Combobox(
            filters, textvariable=self.compatibility, values=(ALL_COMPATIBILITIES, AVAILABLE, UNAVAILABLE),
            width=9, state="readonly")
        self.compatibility_filter.grid(row=0, column=4, sticky="e", padx=(10, 0))
        self.compatibility_filter.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        self.form_controls = ttk.Frame(filters)
        self.form_controls.grid(row=1, column=0, columnspan=5, sticky="w", pady=(8, 0))
        ttk.Label(self.form_controls, text="游戏形态", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self.form = tk.StringVar(self, value=BASE_FORM)
        self.form_box = ttk.Combobox(self.form_controls, textvariable=self.form, state="readonly", width=15)
        self.form_box.pack(side="left")
        self.form_box.bind("<<ComboboxSelected>>", lambda _event: self.change_form())
        self.form_hint = tk.StringVar(self)
        ttk.Label(self.form_controls, textvariable=self.form_hint, style="Muted.TLabel").pack(side="left", padx=(8, 0))
        self.form_controls.grid_remove()

        self.summary = tk.StringVar(self)
        ttk.Label(self, textvariable=self.summary, style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(0, 7))
        listing = ttk.Frame(self)
        listing.grid(row=2, column=0, sticky="nsew")
        listing.rowconfigure(0, weight=1)
        listing.columnconfigure(0, weight=1)
        columns = (
            ("name", "招式", 108), ("source", "方式", 58), ("condition", "条件", 116),
            ("type", "属性", 56), ("category", "分类", 48), ("power", "威力", 43), ("accuracy", "命中", 52),
            ("status", "学习状态", 88),
        )
        self.tree = ttk.Treeview(listing, columns=tuple(key for key, _, _ in columns),
                                 selectmode="browse", show="headings", height=10)
        for key, name, width in columns:
            anchor = "w" if key == "name" else "center"
            self.tree.heading(key, text=name, anchor=anchor)
            self.tree.column(key, width=width, minwidth=width, stretch=key == "name", anchor=anchor)
        self.tree.tag_configure("alternate", background="#f3f6fb")
        self.tree.tag_configure("available", foreground="#246048")
        self.tree.tag_configure("unavailable", foreground="#66778b")
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(listing, orient="vertical", command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(listing, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.selection_changed())
        self.tree.bind("<Button-1>", self.handle_status_click)
        self.tree.bind("<space>", lambda _event: self.toggle_selected())
        if self.open_move is not None:
            self.tree.bind("<Double-1>", lambda event: self.run(lambda: self.open_selected_move(event)))
            self.tree.bind("<Return>", lambda _event: self.run(self.open_selected_move))

        self.detail = tk.StringVar(self)
        status = ttk.Label(self, textvariable=self.detail, style="Muted.TLabel", justify="left")
        status.grid(row=3, column=0, sticky="ew", pady=(5, 8))
        status.bind("<Configure>", lambda event: status.configure(wraplength=event.width))

        actions = ttk.Frame(self)
        actions.grid(row=4, column=0, sticky="ew")
        actions.columnconfigure(3, weight=1)
        self.add_button = ttk.Menubutton(actions, text="添加招式", width=0)
        self.add_button.grid(row=0, column=0, sticky="w", padx=(0, 6))
        menu = tk.Menu(self.add_button, tearoff=False)
        self.add_button.configure(menu=menu)
        self.add_menu = menu
        for source, label in EDITABLE_SOURCES.items():
            menu.add_command(label=f"添加{label}",
                             command=lambda kind=source: self.run(lambda: self.choose_move(kind)))
        self.add_single = ttk.Button(actions, text="添加招式", width=0,
                                     command=lambda: self.run(lambda: self.choose_move(self.locked_source)))
        self.add_single.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.edit_button = ttk.Button(actions, text="调整", width=0, command=lambda: self.run(self.edit_selected))
        self.edit_button.grid(row=0, column=1, sticky="w", padx=(0, 6))
        self.remove_button = ttk.Button(actions, text="移除", width=0, command=lambda: self.run(self.remove_selected))
        self.remove_button.grid(row=0, column=2, sticky="w")
        self.apply_button = ttk.Button(actions, text="应用学习修改", width=0, style="Primary.TButton",
                                       command=lambda: self.run(self.on_apply))
        self.apply_button.grid(row=0, column=4, sticky="e")
        self.refresh()

    def set_record(self, adapter, species_id, *, source=None):
        """Switch records lazily. A source locks the panel to that native table."""
        if source is not None and source not in FIELDS:
            raise ValueError(f"未识别的学习方式（{source}）")
        same_record = adapter is self.adapter and species_id == self.species_id and source == self.locked_source
        if same_record and self.original is not None:
            self.saved_view = self.view()
        elif not same_record:
            self.saved_view = None
        if source != self.locked_source:
            self.source.set(SOURCES[source] if source is not None else ALL_SOURCES)
            self.compatibility.set(ALL_COMPATIBILITIES if source in CATALOGS else AVAILABLE)
        self.locked_source = source
        self.adapter, self.species_id = adapter, species_id
        self.sources = supported_sources(adapter, species_id)
        if source is not None:
            self.sources = tuple(name for name in self.sources if name == source)
        self.original = None
        self.draft, self.moves, self.catalog = {}, {}, {}
        if not same_record and self.query.get():
            self.query.set("")
        self.forms = {}
        self.form.set(BASE_FORM)
        self.form_controls.grid_remove()
        if source is None:
            self.source_box.grid()
        else:
            self.source_box.grid_remove()
        if adapter is not None and not self.ue55:
            self.extension_image = None
            self.reminders, self.form_data = {}, {}
            self.extension_error = False
        self.refresh()

    @property
    def ue55(self):
        return getattr(self.adapter, "id", None) == UltimateEmerald55Adapter.id

    def show(self):
        """Load data on the first visit to this record, preserving its draft on tab switches."""
        if not self.sources or self.original is not None:
            return
        records = getattr(self.adapter, "record_index", self.adapter.records)
        self.moves = {record["id"]: record for record in records("moves") if record["id"]}
        self.catalog = {
            source: {row["id"]: row["move"] for row in records(CATALOGS[source])}
            for source in self.sources if source in CATALOGS
        }
        self.original = {
            source: self.adapter.get_record(source, self.species_id)[FIELDS[source]]
            for source in self.sources
        }
        self.draft = deepcopy(self.original)
        if self.ue55:
            image = self.adapter.rom.data
            if image is not self.extension_image:
                self.extension_image = image
                try:
                    self.reminders, self.form_data = read_extensions(self.adapter)
                    self.extension_error = False
                except (RomError, OSError, struct.error, ValueError):
                    self.reminders, self.form_data = {}, {}
                    self.extension_error = True
            self.forms = {form.name: form for form in self.form_data.get(self.species_id, ())}
            if self.forms:
                self.form_box.configure(values=(BASE_FORM, *self.forms))
                self.form_controls.grid()
        if self.saved_view is not None:
            view = self.saved_view
            self.saved_view = None
            self.restore_view(view)
            return
        self.change_form()

    def view(self):
        return LearnsetView(self.query.get(), self.source.get(), self.compatibility.get(),
                            self.form.get(), next(iter(self.tree.selection()), None), self.tree.yview()[0])

    def restore_view(self, view):
        if self.query.get() != view.query:
            self.query.set(view.query)
        self.source.set(view.source)
        self.compatibility.set(view.compatibility)
        self.form.set(view.form if view.form in self.forms else BASE_FORM)
        self.change_form(view.selected)
        self.tree.yview_moveto(view.scroll)

    def displayed_data(self):
        form = self.forms.get(self.form.get())
        reminders = self.reminders.get(self.species_id, ()) if self.locked_source is None else ()
        if form is None:
            return self.draft, reminders, ()
        draft = self.draft | form.compatibility | {
            "level_up": [{"move": move, "level": level} for move, level in form.levels],
        }
        if form.egg is not None:
            draft["egg"] = form.egg
        if self.locked_source is not None:
            return {self.locked_source: draft[self.locked_source]}, (), ()
        return draft, reminders if form.reminders is None else form.reminders, form.mirror_herb

    def change_form(self, selected=None):
        _, reminders, mirror_herb = self.displayed_data()
        sources = (*self.sources, *(("reminder",) if reminders else ()), *(("mirror_herb",) if mirror_herb else ()))
        labels = (ALL_SOURCES, *(SOURCES[source] for source in sources))
        self.source_box.configure(values=labels)
        if self.source.get() not in labels:
            self.source.set(ALL_SOURCES)
        self.change_source(selected)

    def change_source(self, selected=None):
        active = self.locked_source or next((key for key, name in SOURCES.items() if name == self.source.get()), None)
        has_compatibility = active in self.catalog if active is not None else bool(self.catalog)
        columns = tuple(key for key in self.tree["columns"]
                        if (key != "source" or self.locked_source is None)
                        and (key != "status" or has_compatibility))
        if self.locked_source in CATALOGS and has_compatibility:
            columns = ("name", "status", *(key for key in columns if key not in ("name", "status")))
        if tuple(self.tree["displaycolumns"]) != columns:
            self.tree.configure(displaycolumns=columns)
        self.tree.heading("condition", text="学习时机" if active == "level_up" else "学习目录" if active in CATALOGS else "条件")
        if has_compatibility:
            self.compatibility_filter.grid()
        else:
            self.compatibility_filter.grid_remove()
        self.refresh(selected)

    def has_changes(self):
        return self.original is not None and self.original != self.draft

    def changes(self):
        if self.original is None:
            return {}
        return {
            source: {FIELDS[source]: deepcopy(value)}
            for source, value in self.draft.items() if value != self.original[source]
        }

    def discard(self):
        if self.has_changes():
            self.draft = deepcopy(self.original)
            self.refresh()
            self.on_change()

    def refresh(self, selected=None):
        selected = selected or next(iter(self.tree.selection()), None)
        scroll = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        self.visible_rows.clear()
        if self.original is None:
            self.summary.set("选择左侧宝可梦后查看学习招式")
            self.selection_changed()
            return
        draft, reminders, mirror_herb = self.displayed_data()
        counts = dict.fromkeys(self.sources, 0)
        if reminders:
            counts["reminder"] = 0
        if mirror_herb:
            counts["mirror_herb"] = 0
        active = self.source.get()
        compatibility = self.compatibility.get()
        filter_unavailable = compatibility == UNAVAILABLE and bool(self.compatibility_filter.winfo_manager())
        query = self.query.get()
        unavailable = 0
        for row in learn_rows(draft, self.catalog, reminders, mirror_herb, ue55=self.ue55):
            if row.compatible:
                counts[row.source] += 1
            if active not in (ALL_SOURCES, SOURCES[row.source]):
                continue
            if row.source in CATALOGS:
                status = AVAILABLE if row.compatible else UNAVAILABLE
                unavailable += not row.compatible
            else:
                status = ""
            if filter_unavailable and row.compatible:
                continue
            if compatibility == AVAILABLE and status == UNAVAILABLE:
                continue
            move = self.moves.get(row.move, {})
            if not move_matches(move, row.move, query, ue55=self.ue55):
                continue
            self.visible_rows[row.key] = row
            values = (
                move_label(move, row.move, ue55=self.ue55), SOURCES[row.source], row.condition,
                identifier_label("moves", "type", move["type"]) if "type" in move else "—",
                identifier_label("moves", "category", move["category"]) if "category" in move else "—",
                move.get("power") or "—", f"{move['accuracy']}%" if move.get("accuracy") else "—", status,
            )
            tags = ["alternate"] if len(self.visible_rows) % 2 == 0 else []
            if status:
                tags.append("available" if row.compatible else "unavailable")
            self.tree.insert("", "end", iid=row.key, values=values, tags=tags)
        self.tree.yview_moveto(scroll)
        if selected in self.visible_rows:
            self.tree.selection_set(selected)
            self.tree.see(selected)
        if self.locked_source in CATALOGS:
            count_text = f"{AVAILABLE} {counts[self.locked_source]}  ·  {UNAVAILABLE} {unavailable}"
        else:
            count_text = "  ·  ".join(f"{SOURCES[key]} {count}" for key, count in counts.items())
        overview = f"{len(self.visible_rows)} 条  |  {count_text}"
        if active in (ALL_SOURCES, SOURCES["egg"]) and len(draft.get("egg", ())) > EGG_MOVE_LIMIT:
            overview += f"  ·  仅前 {EGG_MOVE_LIMIT} 项蛋招式可遗传"
        self.summary.set(overview)
        self.selection_changed()

    def selected_row(self):
        return next((self.visible_rows[iid] for iid in self.tree.selection() if iid in self.visible_rows), None)

    @property
    def editable(self):
        return self.original is not None and self.species_id not in (0, 412) and self.form.get() not in self.forms

    def selection_changed(self):
        row = self.selected_row()
        form_hint = ""
        if self.form.get() in self.forms:
            form_hint = "形态专属数据 · 仅查看"
            if self.has_changes():
                form_hint += " · 默认形态有待应用的修改"
        self.form_hint.set(form_hint)
        self.source_box.configure(state="readonly" if self.original is not None else "disabled")
        self.search.configure(state="normal" if self.original is not None else "disabled")
        self.compatibility_filter.configure(state="readonly" if self.catalog else "disabled")
        if row:
            move = self.moves.get(row.move, {})
            label = move_label(move, row.move, numbered=True, ue55=self.ue55)
            if move.get("pp"):
                label += f"  ·  基础使用次数 {move['pp']}"
            if row.source in CATALOGS:
                label += f"  ·  {SOURCES[row.source]}目录槽位 {row.slot}"
            if row.source not in self.draft:
                label += "  ·  引擎扩展 · 仅查看"
            if self.editable and row.source in CATALOGS:
                label += "  ·  点学习状态或按空格切换"
            if self.open_move is not None and row.move in self.moves:
                label += "  ·  双击查看招式详情"
            self.detail.set(label)
        elif self.extension_error and self.original is not None:
            self.detail.set("附加教学数据未通过校验。当前显示通用学习表。")
        elif self.visible_rows and self.editable and self.compatibility_filter.winfo_manager():
            self.detail.set("点学习状态或选中一行后按空格切换。")
        elif self.original is None or self.visible_rows:
            self.detail.set("")
        else:
            self.detail.set("没有符合当前筛选的招式。")

        for index, source in enumerate(EDITABLE_SOURCES):
            self.add_menu.entryconfigure(index, state="normal" if self.editable and source in self.draft else "disabled")
        can_add = self.editable and any(source in self.draft for source in ("level_up", "egg"))
        self.add_button.configure(state="normal" if can_add else "disabled")
        self.add_single.configure(state="normal" if can_add else "disabled")
        if can_add and self.locked_source is None:
            self.add_button.grid()
        else:
            self.add_button.grid_remove()
        if can_add and self.locked_source is not None:
            self.add_single.grid()
        else:
            self.add_single.grid_remove()
        self.apply_button.configure(state="normal" if self.editable and self.has_changes() else "disabled")
        if self.editable:
            self.apply_button.grid()
        else:
            self.apply_button.grid_remove()
        if self.editable and row is not None and row.source in self.draft:
            text = ("设为未开放" if row.compatible else "设为可学") if row.source in CATALOGS else "调整"
            self.edit_button.configure(text=text)
            self.edit_button.grid()
            if row.source in CATALOGS:
                self.remove_button.grid_remove()
            else:
                self.remove_button.grid()
        else:
            self.edit_button.grid_remove()
            self.remove_button.grid_remove()

    def open_selected_move(self, event=None):
        if event is not None and self.is_status_column(event):
            return "break"
        row = self.selected_row() if event is None else self.visible_rows.get(self.tree.identify_row(event.y))
        if self.open_move is not None and row is not None and row.move in self.moves:
            self.open_move(row.move)

    def is_status_column(self, event):
        column = self.tree.identify_column(event.x)
        return (column and self.tree.identify_region(event.x, event.y) == "cell"
                and self.tree.column(column, "id") == "status")

    def handle_status_click(self, event):
        if not self.is_status_column(event):
            return
        row = self.visible_rows.get(self.tree.identify_row(event.y))
        if row is not None:
            self.tree.focus_set()
            self.tree.selection_set(row.key)
            self.tree.focus(row.key)
            self.run(lambda: self.toggle_compatibility(row))
        return "break"

    def toggle_selected(self):
        self.run(lambda: self.toggle_compatibility(self.selected_row()))
        return "break"

    def toggle_compatibility(self, row):
        if not self.editable or row is None or row.source not in CATALOGS:
            return
        previous = tuple(self.visible_rows)
        self.draft[row.source][row.slot] = not row.compatible
        self.refresh(row.key)
        selected = row.key
        if selected not in self.visible_rows and self.visible_rows:
            remaining = tuple(self.visible_rows)
            next_index = min(previous.index(row.key), len(remaining) - 1)
            selected = remaining[next_index]
            self.tree.selection_set(selected)
            self.tree.see(selected)
        if selected in self.visible_rows:
            self.tree.focus(selected)
        self.selection_changed()
        self.on_change()

    def edit_selected(self):
        row = self.selected_row()
        if not self.editable or row is None or row.source not in self.draft:
            return
        if row.source in CATALOGS:
            self.toggle_compatibility(row)
        else:
            self.choose_move(row.source, row)

    def remove_selected(self):
        row = self.selected_row()
        if self.editable and row is not None and row.source in ("level_up", "egg"):
            self.draft[row.source].pop(row.slot)
            self.refresh()
            self.on_change()

    def choose_move(self, source, current=None):
        parent = self.winfo_toplevel()
        window = tk.Toplevel(parent)
        window.title(f"{'调整' if current else '添加'}{EDITABLE_SOURCES[source]}")
        window.transient(parent)
        window.columnconfigure(0, weight=1)
        form = ttk.Frame(window, padding=14)
        form.grid(sticky="nsew")
        form.columnconfigure(1, weight=1)
        labels = {move_label(move, identifier, numbered=True, ue55=self.ue55): identifier
                  for identifier, move in self.moves.items()}
        selected = next((text for text, identifier in labels.items() if current and identifier == current.move), "")
        variable = tk.StringVar(window, value=selected)
        ttk.Label(form, text="招式名称或编号").grid(row=0, column=0, sticky="w", padx=(0, 10))
        box = ttk.Combobox(form, textvariable=variable, values=list(labels), width=24)
        box.grid(row=0, column=1, sticky="ew")

        def matches():
            text = variable.get()
            if text in labels:
                return [text]
            return [label for label, identifier in labels.items()
                    if move_matches(self.moves[identifier], identifier, text, ue55=self.ue55)]

        box.bind("<KeyRelease>", lambda _event: box.configure(values=matches()))
        level = None
        if source == "level_up":
            level = tk.StringVar(window, value=str(self.draft[source][current.slot]["level"] if current else 1))
            ttk.Label(form, text="等级（0 表示进化时习得）" if self.ue55 else "等级").grid(
                row=1, column=0, sticky="w", pady=(8, 0))
            ttk.Spinbox(form, textvariable=level, from_=0, to=100, width=6).grid(
                row=1, column=1, sticky="w", pady=(8, 0))

        def accept():
            found = matches()
            if len(found) != 1:
                messagebox.showerror("请选择招式", "请选择唯一的招式名称或输入完整的招式编号。", parent=window)
                return
            number = None
            if level is not None:
                text = level.get().strip()
                if not text.isdecimal() or not 0 <= int(text) <= 100:
                    messagebox.showerror("等级无效", "请输入 0 到 100 的等级。", parent=window)
                    return
                number = int(text)
            self.stage_move(source, labels[found[0]], number, current)
            window.destroy()

        actions = ttk.Frame(form)
        actions.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(actions, text="取消", command=window.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="确定", style="Primary.TButton", command=lambda: self.run(accept)).pack(side="left")
        window.bind("<Escape>", lambda _event: window.destroy())
        window.bind("<Return>", lambda _event: self.run(accept))

        def focus_dialog(event):
            if event.widget is window:
                window.grab_set()
                box.focus_set()
                box.selection_range(0, "end")

        window.bind("<Map>", focus_dialog)

    def stage_move(self, source, move, level=None, current=None):
        rows = self.draft[source]
        if source == "level_up":
            value = {"move": move, "level": level}
            if current is not None and rows[current.slot]["level"] == level:
                slot = current.slot
                rows[slot] = value
            else:
                if current is not None:
                    rows.pop(current.slot)
                slot = next((index for index, row in enumerate(rows) if row["level"] > level), len(rows))
                rows.insert(slot, value)
        elif current is None:
            slot = len(rows)
            rows.append(move)
        else:
            slot = current.slot
            rows[slot] = move
        self.source.set(SOURCES[source])
        self.change_source(f"{source}:{slot}")
        self.on_change()
