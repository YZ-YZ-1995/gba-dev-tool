"""Browser-facing labels and native values for the editor's record views."""

from functools import cached_property

from .adapters import UltimateEmerald55Adapter
from .form_index import FormIndex, preview_form
from .gui_choices import MOVE_FLAGS, MOVE_FLAG_DETAILS, TYPE_NAMES, identifier_label, options_for, record_name
from .gui_labels import (
    FIELD_GROUPS, FIELD_SLOTS, MOVE_CATALOGS, PARAMETER_NAMES, SPECIES_TABLES, STAT_NAMES, TABLE_LABELS,
    evolution_labels, explain_native_field, field_label, index_records, native_field_options, ordered_tables,
)
from .gui_resources import RESOURCE_NAMES, cry_details, resource_details
from .native_item_help import hold_parameter_templates
from .item_icon import item_icon_available
from .rom import RomError
from .web_engine_reference import ENGINE_TABLES, EngineReference
from .web_learnsets import catalog_slot_label


_CATALOG_FIELDS = {
    ("species", "abilities"): "abilities", ("species", "items"): "items",
    ("tm_moves", "move"): "moves", ("tutor_moves", "move"): "moves",
}
_PARAMETER_KINDS = {"道具": "items", "招式": "moves", "队伍宝可梦": "targets", "招式属性": "types"}
_ART = ("front_sprite", "back_sprite", "icon")
_ENGINE_FIELDS = {
    ("moves", "effect"): ("engine_move_effects", "effect", "查看效果分派"),
    ("items", "hold_effect"): ("engine_hold_effects", "hold_effect", "查看携带效果"),
    ("items", "hold_param"): ("engine_hold_parameters", "hold_effect", "查看参数解释"),
    ("items", "item_type"): ("engine_item_types", "item_type", "查看用途编码"),
}


def _choices(labels):
    return [{"id": identifier, "label": label.replace("[ID ", "[编号 ")} for label, identifier in labels.items()]


class Metadata:
    """Cache display catalogs for a single working-project revision."""

    def __init__(self, project):
        self.project = project
        self.adapter = project.adapter
        self.ue55 = getattr(self.adapter, "id", None) == UltimateEmerald55Adapter.id
        self._indexes = {}
        self._paired_art = {}
        self._dex_names = None
        self._catalog_choices = {}
        self._native_options = {}

    def tables(self):
        tables = [{"id": table, "label": TABLE_LABELS.get(table, table)} for table in ordered_tables(self.adapter.tables)]
        if self.ue55:
            tables.extend({"id": table, "label": label, "readonly": True} for table, label in ENGINE_TABLES.items())
        return tables

    def is_reference(self, table):
        return self.ue55 and table in ENGINE_TABLES

    @cached_property
    def _reference(self):
        return EngineReference(self.index, adapter=self.adapter)

    def index(self, table):
        if table not in self._indexes:
            self._indexes[table] = index_records(self.project, table)
        return self._indexes[table]

    @cached_property
    def _form_index(self):
        return FormIndex(self.adapter, self.index("species"))

    def _forms(self, identifier):
        return self._form_index.family(identifier) if self.ue55 else ()

    def _named(self, table, row):
        name = record_name(table, row, ue55=self.ue55)
        if table == "species" and self.ue55:
            if kind := self._form_index.kinds.get(row["id"]):
                return f"{name} · {kind}"
        return name

    def _label(self, table, identifier, *, numbered=False):
        row = self.index(table).get(identifier) if table in self.adapter.tables else None
        code = "内部编号" if table == "species" else "编号"
        if row is None:
            return f"目录未收录{TABLE_LABELS.get(table, '条目')}（{code} {identifier}）"
        name = self._named(table, row)
        return f"{name}（{code} {identifier}）" if numbered else name

    def _name(self, table, row):
        if "name" in row:
            return self._named(table, row)
        if table in SPECIES_TABLES:
            return self._label("species", row["id"])
        if table in MOVE_CATALOGS:
            return self._label("moves", row["move"])
        if table == "dex" and "species" in self.adapter.tables:
            if self._dex_names is None:
                self._dex_names = {}
                for species in self.index("species").values():
                    if species.get("national_dex") and species.get("name"):
                        self._dex_names.setdefault(species["national_dex"], record_name("species", species, ue55=self.ue55))
            return self._dex_names.get(row["id"], "图鉴条目")
        return TABLE_LABELS.get(table, "条目")

    def _row(self, table, row):
        identifier = row["id"]
        summary = {"id": identifier, "name": self._name(table, row)}
        if table in SPECIES_TABLES and "species" in self.adapter.tables:
            species = self.index("species").get(identifier, row)
            if dex := species.get("national_dex"):
                summary["national_dex"] = dex
            summary["types"] = [identifier_label("species", "types", value).replace("[ID ", "[编号 ")
                                for value in dict.fromkeys(species.get("types", ()))]
        elif table == "moves" and "type" in row:
            summary["types"] = [identifier_label("moves", "type", row["type"]).replace("[ID ", "[编号 ")]
            summary["detail"] = summary["types"][0]
        elif table in MOVE_CATALOGS:
            summary["detail"] = catalog_slot_label(table.removesuffix("_moves"), identifier, ue55=self.ue55)
        return summary

    def rows(self, table):
        if self.is_reference(table):
            return self._reference.rows(table)
        return [self._row(table, row) for row in self.index(table).values()]

    def _catalog(self, table):
        if table not in self._catalog_choices:
            self._catalog_choices[table] = [
                {"id": identifier, "label": self._label(table, identifier, numbered=True)}
                for identifier in self.index(table)
            ] if table in self.adapter.tables else []
        return self._catalog_choices[table]

    def _field(self, table, record, key, group):
        value = record[key]
        field = {"key": key, "label": field_label(table, record, key, value, ue55=self.ue55),
                 "group": group, "value": value}
        if key == "description":
            field.update(value=value.replace("{换行}", "\n"), multiline=True)
        catalog = _CATALOG_FIELDS.get((table, key))
        if catalog and self._catalog(catalog):
            field["choices"] = self._catalog(catalog)
            if table in MOVE_CATALOGS and value:
                field["choices"] = [choice for choice in field["choices"] if choice["id"]]
        elif labels := options_for(table, key, value):
            field["choices"] = _choices(labels)
            field["numeric"] = key in ("gender_ratio", "target")
        if key == "stats" and table == "species":
            field["slotLabels"] = STAT_NAMES
        elif self.ue55 and (table, key) == ("species", "ev_yield"):
            # Show Speed last while keeping its original two-bit ROM slot.
            field["evYieldSlots"] = [{"label": STAT_NAMES[index], "shift": index * 2}
                                    for index in (0, 1, 2, 4, 5, 3)]
            field["help"] = "击倒这只宝可梦时提供的基础努力值。每项 0–3 点。"
        elif key in FIELD_SLOTS:
            field["slotLabels"] = FIELD_SLOTS[key]
        if self.ue55 and key in ("effect", "hold_effect", "item_type"):
            cache_key = (table, key, record.get("pocket") if key == "item_type" else None)
            if cache_key not in self._native_options:
                self._native_options[cache_key] = native_field_options(table, record, key, self.index)
            options = self._native_options[cache_key]
            field["choices"] = [{"id": code, "label": f"{label} [编号 {code}]"} for code, (label, _) in options.items()]
            field["numeric"] = True
            field["hints"] = {code: text for code, (_, text) in options.items()}
            if key == "effect" and record.get("description"):
                explanation = record["description"].replace("{换行}", "")
                previous = field["hints"].get(value, "当前编号的通用行为尚未核实。")
                field["hints"][value] = f"{previous}\n本招式说明 · {explanation}"
            field["hintFallback"] = "这个编号的行为尚未核实。"
        elif self.ue55 and key in ("flags", "hold_param"):
            field["hint"] = explain_native_field(table, record, key, value, self.index)
            if key == "flags":
                field["bits"] = [{"mask": mask, "label": label, "description": MOVE_FLAG_DETAILS[mask]}
                                 for mask, label in MOVE_FLAGS.items()]
            if key == "hold_param":
                field["parameterHints"] = hold_parameter_templates(record)
                field["hintFallback"] = "这个携带效果如何读取参数尚未核实。"
        if self.ue55 and (destination := _ENGINE_FIELDS.get((table, key))):
            catalog, field_key, label = destination
            field["engineLookup"] = {"table": catalog, "key": field_key, "label": label,
                                     "ids": self._reference.identifiers(catalog)}
        elif self.ue55 and (table, key) == ("moves", "flags") and type(value) is int:
            field["engineLookup"] = {"table": "engine_move_flags", "key": key, "masks": [*MOVE_FLAGS, 0x80]}
        return field

    def _evolution(self, record):
        from . import native_walking_evolution as walking

        rows = record["evolutions"]
        methods, references = evolution_labels(rows, record["id"])
        parameter_labels = PARAMETER_NAMES | references
        target = walking.SPECIES.get(record["id"])
        if target is not None and any(row == {"method": walking.METHOD, "target": target,
                                               "parameter": walking.REQUIRED_STEPS, "qualifier": 0, "auxiliary": 0}
                                      for row in rows):
            parameter_labels[walking.METHOD] = "步数"
        return {
            "methods": _choices(methods), "targets": self._catalog("species"),
            "items": self._catalog("items"), "moves": self._catalog("moves"),
            "types": _choices({f"{name} [编号 {value}]": value for value, name in TYPE_NAMES.items()}),
            "parameterKinds": {method: _PARAMETER_KINDS[label] for method, label in references.items()},
            "parameterLabels": parameter_labels, "auxiliaryKinds": {26: "types"},
            "qualifierLabels": {32: "天气编号", 33: "地图组编号"},
            "auxiliaryLabels": {26: "队伍属性", 33: "组内地图编号"},
        }

    def _assets(self, identifier):
        forms = self._forms(identifier)
        assets = {"forms": [{"id": form.species, "label": form.label, "preview": index, "linked": form.paired_art is None}
                            for index, form in enumerate(forms)]}
        if manager := getattr(self.project, "resources", None):
            try:
                resources = manager.list_resources(identifier)
            except ValueError:
                resources = []
            assets["resources"] = []
            for item in resources:
                kind = item["kind"]
                editable = item.get("editable", True)
                assets["resources"].append({
                    "kind": kind, "label": RESOURCE_NAMES.get(kind, kind), "details": resource_details(item),
                    "preview": editable and kind in _ART, "canEdit": editable, "download": editable,
                })
            assets["portrait"] = any(item["kind"] == "icon" and item["preview"] for item in assets["resources"])
        if manager := getattr(self.project, "cries", None):
            try:
                info = manager.read(identifier)
            except ValueError:
                info = None
            if info is not None:
                assets["cry"] = cry_details(info, lambda value: self._label("species", value, numbered=True))
                assets["cryEditable"] = info.get("editable", False)
        if assets.get("cryEditable") or any(item["canEdit"] for item in assets.get("resources", ())):
            assets["speciesOptions"] = [item for item in self._catalog("species") if item["id"] not in (0, identifier)]
        return assets

    def detail(self, table, identifier):
        if self.is_reference(table):
            try:
                return self._reference.detail(table, identifier)
            except KeyError as error:
                raise RomError("找不到这个引擎条目，请从资料表选择编号。") from error
        record = self.adapter.get_record(table, identifier)
        summary = self._row(table, record)
        keys = {key: value for key, value in record.items() if key != "id" and not key.startswith("_")}
        groups = [(group, key) for group, names in FIELD_GROUPS.get(table, ()) for key in names if key in keys]
        rest = keys.keys() - {key for _, key in groups}
        groups.extend(("资料", key) for key in keys if key in rest)
        meta = f"{TABLE_LABELS.get(table, table)} · 编号 {identifier}"
        links = []
        if table in SPECIES_TABLES:
            meta = f"{TABLE_LABELS[table]} · 内部编号 {identifier}"
            if dex := summary.get("national_dex"):
                meta += f" · 全国图鉴 {dex:04d}"
                if table == "species":
                    links.append(("查看图鉴", "dex", dex))
            if table == "species":
                links.append(("查看进化", "evolutions", identifier))
            else:
                links.append(("查看宝可梦", "species", identifier))
        elif table in MOVE_CATALOGS:
            meta = f"{summary['detail']} · 原始槽位 {identifier:02d}"
            move = record["move"]
            if move:
                meta += f" · 招式编号 {move}"
                links.append(("查看招式", "moves", move))
        elif table == "moves" and "category" in record:
            meta += f" · {identifier_label('moves', 'category', record['category'])}"
        elif table == "dex":
            meta = f"全国图鉴 {identifier:04d}"
        readonly = self.ue55 and ((identifier == 0 and table in (*SPECIES_TABLES, "moves", "abilities", "items"))
                                 or (identifier == 412 and table in SPECIES_TABLES))
        return {
            **summary, "table": table, "meta": meta, "readonly": readonly,
            "fields": [self._field(table, record, key, group) for group, key in groups],
            "links": [{"label": label, "table": kind, "id": value} for label, kind, value in links
                      if kind in self.adapter.tables and value in self.index(kind)],
            **({"evolution": self._evolution(record)} if table == "evolutions" and "evolutions" in record else {}),
            **(self._assets(identifier) if table == "species" else {}),
            **({"itemIcon": self.ue55 and item_icon_available(self.project, identifier)} if table == "items" else {}),
        }

    def form_preview(self, identifier, preview, kind, *, shiny=False):
        forms = self._forms(identifier)
        if kind not in _ART[:2] or type(preview) is not int or not 0 <= preview < len(forms):
            raise RomError("当前宝可梦没有这个形态或可预览资源。")
        return preview_form(self.project, forms[preview], kind, shiny, self._paired_art)
