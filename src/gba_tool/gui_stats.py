"""Editable base-stat bars with a stable ROM-order field value."""

import tkinter as tk
from tkinter import ttk


STAT_MAX = 255
ROW_DEFINITIONS = (
    (0, "体力", "#4178c5"),
    (1, "攻击", "#b77339"),
    (2, "防御", "#398977"),
    (4, "特攻", "#b77339"),
    (5, "特防", "#398977"),
    (3, "速度", "#7a63b0"),
)
TRACK = "#e8eef7"


def _read_stat(text, name):
    text = text.strip()
    if text.isdecimal():
        try:
            number = int(text, 10)
        except ValueError:
            pass
        else:
            if number <= STAT_MAX:
                return number
    raise ValueError(f"{name}需要填写 0–{STAT_MAX} 的整数。")


class StatEditor(ttk.Frame):
    """Edit species stats in display order and serialize in ROM order."""

    def __init__(self, parent, values, *, on_change=None):
        super().__init__(parent, padding=(0, 0, 2, 2))
        self._initial = tuple(str(value) for value in values)
        self._variables = tuple(tk.StringVar(self, value=value) for value in self._initial)
        self._on_change = on_change
        self._restoring = False
        self._rows = []
        self.columnconfigure(1, weight=1)

        style = ttk.Style(self)
        style.map("BaseStat.TSpinbox", fieldbackground=[("invalid", "#fbe9e9")],
                  foreground=[("invalid", "#9d3030")])
        for row, (index, name, color) in enumerate(ROW_DEFINITIONS):
            ttk.Label(self, text=name, width=5).grid(row=row, column=0, sticky="w", pady=2)
            bar = tk.Canvas(self, width=88, height=8, background=TRACK, highlightthickness=0,
                            borderwidth=0, takefocus=False)
            bar.grid(row=row, column=1, sticky="ew", padx=(8, 12), pady=2)
            bar.create_rectangle(0, 0, 0, 8, fill=color, outline="", tags=("value",))
            bar.bind("<Configure>", lambda event, i=index, label=name: self._draw_bar(event.widget, i, label))
            entry = ttk.Spinbox(self, from_=0, to=STAT_MAX, increment=1, width=4, justify="right",
                                style="BaseStat.TSpinbox", textvariable=self._variables[index])
            entry.grid(row=row, column=2, sticky="e", pady=2)
            self._rows.append((index, name, bar, entry))

        ttk.Separator(self).grid(row=6, column=0, columnspan=3, sticky="ew", pady=(5, 4))
        self._total = tk.StringVar(self)
        ttk.Label(self, textvariable=self._total, style="Section.TLabel").grid(row=7, column=0, columnspan=3, sticky="e")
        self._traces = tuple(variable.trace_add("write", self._edited) for variable in self._variables)
        self._refresh()

    def changed(self):
        return any(variable.get() != initial for variable, initial in zip(self._variables, self._initial))

    def value(self):
        values = [0] * len(ROW_DEFINITIONS)
        for index, name, _ in ROW_DEFINITIONS:
            values[index] = _read_stat(self._variables[index].get(), name)
        return values

    def restore(self):
        """Restore the record values as originally presented by this editor."""
        if self.changed():
            self._restoring = True
            try:
                for variable, initial in zip(self._variables, self._initial):
                    variable.set(initial)
            finally:
                self._restoring = False
            self._edited()

    def _draw_bar(self, bar, index, name):
        try:
            stat = _read_stat(self._variables[index].get(), name)
        except ValueError:
            stat = None
        width = max(1, bar.winfo_width() * stat // STAT_MAX) if stat else 0
        bar.coords("value", 0, 0, width, bar.winfo_height())
        return stat

    def _refresh(self):
        values = []
        for index, name, bar, entry in self._rows:
            value = self._draw_bar(bar, index, name)
            entry.state(["invalid" if value is None else "!invalid"])
            values.append(value)
        self._total.set("总和 —" if None in values else f"总和 {sum(values)}")

    def _edited(self, *_):
        if not self._restoring:
            self._refresh()
            if self._on_change is not None:
                self._on_change()

    def destroy(self):
        for variable, trace in zip(self._variables, self._traces):
            variable.trace_remove("write", trace)
        super().destroy()
