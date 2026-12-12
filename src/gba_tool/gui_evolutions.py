"""A slot editor for the adapter's five-field evolution records."""

import tkinter as tk
from tkinter import ttk

from . import native_walking_evolution as walking
from .gui_choices import TYPE_NAMES
from .gui_labels import PARAMETER_NAMES, PARAMETER_REFERENCES, evolution_labels


FIELDS = ("method", "target", "parameter", "qualifier", "auxiliary")
RAW_FIELDS = {
    "parameter": ("参数", 65535),
    "qualifier": ("条件标记", 255),
    "auxiliary": ("附加值", 65535),
}
EMPTY_METHOD = "空槽"
EMPTY_TARGET = "未设置"


def _bounded_integer(text, label, limit):
    try:
        number = int(text, 16 if text.lower().startswith("0x") else 10)
        if 0 <= number <= limit:
            return number
    except ValueError:
        pass
    raise ValueError(f"{label}需要填写 0–{limit} 的整数。")


class EvolutionEditor(ttk.Frame):
    """Render used and empty slots while preserving their exact positions."""

    def __init__(self, parent, rows, *, species, methods, on_change, items=None, moves=None, species_id=None):
        super().__init__(parent)
        self._source = tuple(dict(row) for row in rows)
        self._on_change = on_change
        self._walker_target = walking.SPECIES.get(species_id)
        methods, self._parameter_kinds = evolution_labels(self._source, species_id, methods)
        self._species = {label: identifier for label, identifier in species.items() if identifier}
        self._species = {EMPTY_TARGET: 0, **self._species}
        self._species_ids = set(self._species.values())
        self._methods = {label: identifier for label, identifier in methods.items() if identifier}
        self._methods = {EMPTY_METHOD: 0, **self._methods}
        self._species_labels = {identifier: label for label, identifier in self._species.items()}
        self._method_labels = {identifier: label for label, identifier in self._methods.items()}
        self._parameter_choices = {
            "道具": items or {}, "招式": moves or {}, "队伍宝可梦": self._species,
            "招式属性": {f"{name} [编号 {value}]": value for value, name in TYPE_NAMES.items()},
        }
        self._parameter_labels = {kind: {value: label for label, value in choices.items()}
                                  for kind, choices in self._parameter_choices.items()}
        self._empty = {key: "0" for key in FIELDS} | {"method": EMPTY_METHOD, "target": EMPTY_TARGET}
        for row in self._source:
            method, target = row["method"], row["target"]
            self._method_labels.setdefault(method, f"未识别的条件 [编号 {method}]")
            self._species_labels.setdefault(target, f"未收录的目标 [编号 {target}]")
        self._initial = tuple({key: str(row[key]) for key in FIELDS} | {
            "method": self._method_labels[row["method"]], "target": self._species_labels[row["target"]],
            "parameter": self._parameter_text(row["method"], row["parameter"]),
        } for row in self._source)
        self._slots = [dict(slot) for slot in self._initial]
        self._selected = None
        self._loading_slot = False

        self.columnconfigure(0, weight=1)
        self._tree = ttk.Treeview(self, columns=("slot", "method", "target", "parameter"), show="headings",
                                  selectmode="browse", height=max(1, min(5, len(self._slots))))
        for name, title, width, stretch in (
            ("slot", "槽位", 46, False), ("method", "进化条件", 154, True),
            ("target", "目标宝可梦", 140, True), ("parameter", "条件要求", 136, True),
        ):
            self._tree.heading(name, text=title, anchor="w")
            self._tree.column(name, width=width, minwidth=36, stretch=stretch, anchor="w")
        self._tree.tag_configure("empty", foreground="#60718a")
        self._tree.grid(row=0, column=0, sticky="ew")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self._tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self._tree.configure(yscrollcommand=scroll.set)
        for index in range(len(self._slots)):
            self._tree.insert("", "end", iid=str(index))
            self._draw_slot(index)
        self._tree.bind("<<TreeviewSelect>>", self._select_slot)

        form = ttk.Frame(self)
        form.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        form.columnconfigure(1, weight=1)
        self._variables = {key: tk.StringVar(self) for key in FIELDS}
        self._details = tk.StringVar(self)
        self._parameter_name = tk.StringVar(self, value="参数")
        ttk.Label(form, textvariable=self._details, style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self._clear_button = ttk.Button(form, text="清空此槽", command=self._clear_slot)
        self._clear_button.grid(row=0, column=1, sticky="e")
        self._method = ttk.Combobox(form, state="readonly", textvariable=self._variables["method"])
        self._target = ttk.Combobox(form, textvariable=self._variables["target"], postcommand=self._filter_targets)
        self._target.bind("<KeyRelease>", self._filter_targets)
        for row, (label, widget) in enumerate((("进化条件", self._method), ("目标宝可梦", self._target)), 1):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
            widget.grid(row=row, column=1, sticky="ew", pady=3)
        ttk.Label(form, textvariable=self._parameter_name).grid(row=3, column=0, sticky="w", pady=3)
        self._parameter_entry = ttk.Entry(form, textvariable=self._variables["parameter"])
        self._parameter_entry.grid(row=3, column=1, sticky="ew", pady=3)
        self._parameter_choice = ttk.Combobox(form, textvariable=self._variables["parameter"],
                                              postcommand=self._filter_parameters)
        self._parameter_choice.grid(row=3, column=1, sticky="ew", pady=3)
        self._parameter_choice.bind("<KeyRelease>", self._filter_parameters)
        numeric = ttk.Frame(form)
        numeric.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self._raw_names = {key: tk.StringVar(self) for key in ("qualifier", "auxiliary")}
        for column, (key, name) in enumerate(self._raw_names.items()):
            numeric.columnconfigure(column * 2 + 1, weight=1)
            ttk.Label(numeric, textvariable=name).grid(row=0, column=column * 2, sticky="w", padx=(0, 4))
            ttk.Entry(numeric, textvariable=self._variables[key], width=6).grid(
                row=0, column=column * 2 + 1, sticky="ew", padx=(0, 8))

        if self._slots:
            selected = next((i for i, slot in enumerate(self._slots) if slot != self._empty), 0)
            self._tree.selection_set(str(selected))
            self._tree.focus(str(selected))
            self._tree.see(str(selected))
            self._select_slot()
        else:
            form.grid_remove()
        self._traces = {key: variable.trace_add("write", self._edit_slot) for key, variable in self._variables.items()}

    def changed(self):
        return any(slot != old for slot, old in zip(self._slots, self._initial))

    def value(self):
        result = []
        for index, (slot, original) in enumerate(zip(self._slots, self._source)):
            try:
                method = self._methods.get(slot["method"])
                if method is None:
                    if slot["method"] != self._method_labels[original["method"]]:
                        raise ValueError("请选择有效的进化条件。")
                    method = original["method"]
                target = self._species.get(slot["target"])
                if target is None:
                    if slot["target"] == self._species_labels[original["target"]]:
                        target = original["target"]
                    else:
                        target = _bounded_integer(slot["target"].strip(), "目标编号", 65535)
                        if target not in self._species_ids and target != original["target"]:
                            raise ValueError("请选择列表中的目标宝可梦。")
                row = {}
                for key, (_, maximum) in RAW_FIELDS.items():
                    if key == "parameter":
                        row[key] = self._parameter_value(method, slot[key])
                    else:
                        row[key] = _bounded_integer(slot[key].strip(), self._field_name(method, key), maximum)
            except ValueError as error:
                raise ValueError(f"槽位 {index + 1} · {error}") from error
            result.append({"method": method, "target": target, **row})
        return result

    def _draw_slot(self, index):
        slot = self._slots[index]
        empty = slot == self._empty
        method = self._methods.get(slot["method"], self._source[index]["method"])
        detail = slot["parameter"]
        try:
            value = self._parameter_value(method, detail)
        except ValueError:
            pass
        else:
            label = self._parameter_name_for(method, slot)
            detail = self._parameter_text(method, value)
            if detail == str(value):
                detail = f"{label} {value}" if label != "参数" or value else "—"
        if method == 26:
            try:
                type_id = _bounded_integer(slot["auxiliary"].strip(), "队伍属性", 65535)
            except ValueError:
                pass
            else:
                detail += f" · {TYPE_NAMES.get(type_id, f'属性编号 {type_id}')}"
        target = slot["target"]
        if target.strip().isdecimal() or target.strip().lower().startswith("0x"):
            try:
                target = self._species_labels.get(_bounded_integer(target.strip(), "目标编号", 65535), target)
            except ValueError:
                pass
        self._tree.item(str(index), values=(index + 1, slot["method"], "—" if empty else target,
                                            "—" if empty else detail),
                        tags=("empty",) if empty else ())

    def _field_name(self, method, field):
        if field == "parameter":
            reference = self._parameter_kinds.get(method)
            return f"{reference}编号" if reference else PARAMETER_NAMES.get(method, "参数")
        if method == 26 and field == "auxiliary":
            return "队伍属性编号"
        if method == 32 and field == "qualifier":
            return "天气编号"
        if method == 33:
            return "地图组编号" if field == "qualifier" else "组内地图编号"
        return RAW_FIELDS[field][0]

    def _parameter_name_for(self, method, slot):
        if (method == walking.METHOD and self._walker_target is not None
                and self._species_labels.get(self._walker_target) == slot["target"]
                and slot["parameter"] == str(walking.REQUIRED_STEPS)
                and slot["qualifier"] == slot["auxiliary"] == "0"):
            return "步数"
        return self._field_name(method, "parameter")

    def _parameter_value(self, method, text):
        text = text.strip()
        choice = self._parameter_choices.get(self._parameter_kinds.get(method), {}).get(text)
        if choice is not None:
            return choice
        return _bounded_integer(text, self._field_name(method, "parameter"), RAW_FIELDS["parameter"][1])

    def _parameter_text(self, method, value):
        return self._parameter_labels.get(self._parameter_kinds.get(method), {}).get(value, str(value))

    def _select_slot(self, _event=None):
        selected = self._tree.selection()
        if selected and int(selected[0]) != self._selected:
            self._selected = index = int(selected[0])
            self._details.set(f"槽位 {index + 1}")
            method = self._initial[index]["method"]
            options = tuple(self._methods) if method in self._methods else (*self._methods, method)
            self._method.configure(values=options)
            self._load_slot()

    def _load_slot(self):
        slot = self._slots[self._selected]
        self._loading_slot = True
        try:
            for key, variable in self._variables.items():
                variable.set(slot[key])
        finally:
            self._loading_slot = False
        self._update_slot_actions(slot)

    def _filter_targets(self, _event=None):
        query = self._variables["target"].get()
        existing = self._initial[self._selected]["target"]
        choices = self._species if existing in self._species else self._species | {existing: self._source[self._selected]["target"]}
        self._target.configure(values=self._filtered_choices(choices, query))

    def _filter_parameters(self, _event=None):
        method = self._methods.get(self._variables["method"].get(), self._source[self._selected]["method"])
        choices = self._parameter_choices.get(self._parameter_kinds.get(method), {})
        self._parameter_choice.configure(values=self._filtered_choices(choices, self._variables["parameter"].get()))

    @staticmethod
    def _filtered_choices(choices, text):
        query = text.strip()
        if not query or query in choices:
            return tuple(choices)
        if query.isdecimal() or query.lower().startswith("0x"):
            try:
                identifier = _bounded_integer(query, "编号", 65535)
            except ValueError:
                return ()
            return tuple(label for label, value in choices.items() if value == identifier)
        return tuple(label for label in choices if query.casefold() in label.casefold())

    def _edit_slot(self, *_):
        if not self._loading_slot and self._selected is not None:
            slot = {key: variable.get() for key, variable in self._variables.items()}
            previous = self._slots[self._selected]
            changed_method = slot["method"] != previous["method"]
            if changed_method:
                original = self._source[self._selected]["method"]
                old_method = self._methods.get(previous["method"], original)
                new_method = self._methods.get(slot["method"], original)
                try:
                    value = self._parameter_value(old_method, slot["parameter"])
                except ValueError:
                    pass
                else:
                    slot["parameter"] = self._parameter_text(new_method, value)
            self._slots[self._selected] = slot
            if changed_method:
                self._load_slot()
            else:
                self._update_slot_actions(slot)
            self._draw_slot(self._selected)
            self._on_change()

    def _update_slot_actions(self, slot):
        method = self._methods.get(slot["method"], self._source[self._selected]["method"])
        kind = self._parameter_kinds.get(method)
        choices = self._parameter_choices.get(kind)
        self._parameter_name.set(kind if choices else self._parameter_name_for(method, slot))
        if choices:
            self._parameter_entry.grid_remove()
            self._parameter_choice.grid()
        else:
            self._parameter_choice.grid_remove()
            self._parameter_entry.grid()
        for key, name in self._raw_names.items():
            name.set(self._field_name(method, key))
        self._clear_button.configure(state="disabled" if slot == self._empty else "normal")

    def _clear_slot(self):
        self._slots[self._selected] = dict(self._empty)
        self._load_slot()
        self._draw_slot(self._selected)
        self._on_change()

    def destroy(self):
        for key, trace in self._traces.items():
            self._variables[key].trace_remove("write", trace)
        super().destroy()
