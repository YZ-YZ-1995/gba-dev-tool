"""Read-only species-family and palette previews from the working ROM."""

import base64
import tkinter as tk
from tkinter import ttk

from .form_index import EVO_ROW, FormIndex, known_form_kind, preview_form


class FormPreviewPanel(ttk.Frame):
    """Choose a related visual form while keeping the edited record selected."""

    def __init__(self, parent, *, open_species, run):
        super().__init__(parent, padding=14)
        self.project = None
        self.species = None
        self.records = {}
        self.forms = {}
        self.indexed = None
        self.index_stamp = None
        self.paired_art = {}
        self.displayed = None
        self.images = []

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        controls = ttk.Frame(self)
        controls.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        controls.columnconfigure(1, weight=1)
        ttk.Label(controls, text="形态").grid(row=0, column=0, padx=(0, 8))
        self.selection = tk.StringVar(master=self)
        self.selector = ttk.Combobox(controls, textvariable=self.selection, state="readonly")
        self.selector.grid(row=0, column=1, sticky="ew")
        self.selector.bind("<<ComboboxSelected>>", lambda _event: run(self.render))
        self.shiny = tk.BooleanVar(master=self, value=False)
        ttk.Checkbutton(controls, text="异色", variable=self.shiny,
                        command=lambda: run(self.render)).grid(row=0, column=2, padx=(10, 0))
        self.open_button = ttk.Button(controls, text="打开形态资料",
                                      command=lambda: run(lambda: open_species(self.forms[self.selection.get()].species)))
        self.open_button.grid(row=0, column=3, padx=(10, 0))

        pictures = ttk.Frame(self)
        pictures.grid(row=1, column=0, sticky="nsew")
        pictures.columnconfigure((0, 1), weight=1, uniform="sprites")
        pictures.rowconfigure(0, weight=1)
        self.pictures = []
        for column, (title, resource) in enumerate((("正面", "front_sprite"), ("背面", "back_sprite"))):
            frame = ttk.LabelFrame(pictures, text=title, padding=8)
            frame.grid(row=0, column=column, sticky="nsew", padx=(0, 6) if column == 0 else (6, 0))
            frame.columnconfigure(0, weight=1)
            frame.rowconfigure(0, weight=1)
            image = ttk.Label(frame, anchor="center", justify="center")
            image.grid(row=0, column=0, sticky="nsew")
            self.pictures.append((resource, image))
        self.hint = tk.StringVar(master=self)
        ttk.Label(self, textvariable=self.hint, style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))

    def set_record(self, project=None, species=None, records=None):
        if project is not self.project:
            self.indexed = None
        if (project, species) != (self.project, self.species):
            self.selection.set("")
            self.displayed = None
        self.project, self.species = project, species
        self.records = records or {}

    def _stamp(self):
        rom = self.project.rom
        history = getattr(rom, "history", ())
        return self.records, len(history), history[-1] if history else None

    def show(self):
        if self.project is None:
            return
        stamp = self._stamp()
        if (self.indexed is None or self.index_stamp[0] is not stamp[0]
                or self.index_stamp[1] != stamp[1] or self.index_stamp[2] is not stamp[2]):
            self.indexed = FormIndex(self.project.adapter, self.records)
            self.index_stamp = stamp
            self.displayed = None
            self.paired_art.clear()
        related = self.indexed.family(self.species)
        self.forms = {form.label: form for form in related}
        self.selector.configure(values=tuple(self.forms), state="readonly" if related else "disabled")
        if self.selection.get() not in self.forms:
            self.selection.set(next((form.label for form in related if form.species == self.species), ""))
        self.hint.set(f"同图鉴形态 {len(related)} 项" if related else "没有可预览的形态")
        self.render()

    def render(self):
        form = self.forms.get(self.selection.get())
        self.open_button.configure(state="normal" if form and form.paired_art is None
                                   and form.species != self.species else "disabled")
        requested = (form, self.shiny.get())
        if requested == self.displayed:
            return
        self.displayed = requested
        self.images.clear()
        for kind, label in self.pictures:
            label.configure(image="", text="")
            if form is None:
                continue
            try:
                png = self._preview_png(form, kind, requested[1])
                picture = tk.PhotoImage(master=self, data=base64.b64encode(png)).zoom(3, 3)
            except (ValueError, tk.TclError):
                label.configure(text="缺少可预览的精灵图")
            else:
                label.configure(image=picture)
                self.images.append(picture)

    def _preview_png(self, form, kind, shiny):
        return preview_form(self.project, form, kind, shiny, self.paired_art)
