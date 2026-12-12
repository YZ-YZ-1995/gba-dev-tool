"""Cross-links backed by the exact ROM described in the bundled map."""

from functools import cached_property
from gzip import compress
from hashlib import sha256
from importlib.resources import files
import json
from urllib.parse import urlencode

from .adapters import UltimateEmerald55Adapter
from .item_icon import item_icon_spans
from .resource_manager import TABLES as RESOURCE_TABLES, VERIFIED_SHA256
from .resources import ResourceError
from .rom import RomError
from .web_engine_reference import move_effect_script_slot

_MAIN_ROWS = {"species": "宝可梦基础资料", "moves": "招式战斗数值", "items": "道具资料"}
_TABLE_ROWS = {**_MAIN_ROWS, "abilities": "特性名称", "dex": "全国图鉴资料", "evolutions": "进化条件",
               "level_up": "升级招式指针", "tm": "学习器相容性", "tutor": "教学招式相容性",
               "tm_moves": "学习器招式编号", "tutor_moves": "教学招式编号"}
_SPECIES_TABLES = {"species", "evolutions", "level_up", "egg", "tm", "tutor"}
# SHA and applied transaction count of the packaged next108 build receipt.
_CHECKPOINTS = {"eb08d184c73b67a568feebb811a436e7add79ca42610e4dd44e3e41be222523e": 747}
IMAGE_ROLES = {
    "front_sprite": "正面精灵图", "back_sprite": "背面精灵图", "icon": "宝可梦小图标",
    "normal_palette": "普通调色板", "shiny_palette": "异色调色板", "icon_palette": "小图标调色板",
    "footprint": "宝可梦脚印图", "item_art": "道具图标", "item_palette": "道具图标调色板",
}
_IMAGE_LINK_ORDER = {role: index for index, role in enumerate(IMAGE_ROLES)}


class RomMap:
    def __init__(self, report):
        self.report = report
        data = report["editor"]
        self.sha256 = data["sha256"]
        self.project_path = data["projectPath"]
        self.tables = data["tables"]
        self.record_names = data.get("recordNames", {})
        self.references = {}
        for reference in data.get("references", ()):
            key = reference["table"], reference["id"]
            self.references.setdefault(key, []).append(reference)
        self.images = {}
        for row in report.get("ranges", ()):
            for owner in row.get("owners", ()):
                if not owner.get("editorVisible", True) or owner.get("placeholder"):
                    continue
                key = owner["table"], owner["id"]
                image = (owner["kind"], row["start"], row["end"])
                entries = self.images.setdefault(key, [])
                if image not in entries:
                    entries.append(image)

    def matches(self, project):
        return sha256(project.rom.data).hexdigest() == self.sha256

    def checkpoint(self, project, matches):
        """Return the published bytes only after validating the live journal post-images."""
        rom = project.rom
        if matches:
            return rom.data
        index = _CHECKPOINTS.get(self.sha256)
        if (index is None or getattr(project.adapter, "id", None) != UltimateEmerald55Adapter.id
                or rom.sha256 != VERIFIED_SHA256 or len(rom.history) <= index):
            return None
        data = bytearray(rom.data)
        for transaction in reversed(rom.history[index:]):
            for change in reversed(transaction.changes):
                start, end = change.offset, change.offset + len(change.after)
                if (start < 0 or end > len(data) or len(change.before) != len(change.after)
                        or data[start:end] != change.after):
                    return None
                data[start:end] = change.before
        return bytes(data) if sha256(data).hexdigest() == self.sha256 else None

    @cached_property
    def compressed_report(self):
        payload = json.dumps(self.report, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return compress(payload, compresslevel=3, mtime=0)

    def state(self, matches, compatible=False):
        return {"href": "./?view=rom", "matches": matches, "compatible": matches or compatible,
                "projectPath": self.project_path, "sha256": self.sha256}

    @staticmethod
    def href(table, identifier=None, offset=None):
        params = {"view": "rom", "table": table}
        if identifier is not None:
            params["id"] = identifier
        if offset is not None:
            params["offset"] = f"0x{offset:08X}"
        return "./?" + urlencode(params)

    def _table_locations(self, table, identifier):
        for span in self.tables.get(table, ()):
            start, end = span["start"], span["end"]
            if "records" in span:
                interval = next((row for row in span["records"] if row["id"] == identifier), None)
                if interval is not None:
                    yield span["label"], interval["start"], interval["end"]
            elif "stride" in span:
                stride = span["stride"]
                row_start = start + (identifier - span["firstId"]) * stride
                if start <= row_start and row_start + stride <= end:
                    yield span["label"], row_start, row_start + stride

    @staticmethod
    def _current_row(project, table, identifier):
        adapter = project.adapter
        if table == "evolutions":
            start, slots = adapter._evolution_location(identifier)
            size = slots * 8
        else:
            catalog = adapter.catalogs if table in ("items", "abilities") else adapter
            descriptor, start = catalog._table(table, identifier)
            size = descriptor["stride"]
        if size <= 0:
            raise RomError("此记录没有固定宽度")
        project.rom.read(start, size)
        return start, start + size

    def stable_reference(self, project, checkpoint, table, identifier):
        if identifier is None:
            return table in self.tables or table in self.record_names
        if table.startswith("engine_"):
            if str(identifier) not in self.record_names.get(table, {}) and (table, identifier) not in self.references:
                return False
            if table == "engine_move_effects":
                return move_effect_script_slot(project.rom, identifier) is not None
            return True
        if table not in self.tables:
            return False
        try:
            rom = project.rom
            if table in _SPECIES_TABLES and identifier > 0:
                mapping = project.adapter._national_dex_base() + (identifier - 1) * 2
                if (mapping not in {start for _, start, end in self._table_locations("species", identifier)
                                    if end - start == 2}
                        or rom.read(mapping, 2) != checkpoint[mapping:mapping + 2]):
                    return False
            if table == "egg":
                return bool(list(self._table_locations(table, identifier)))
            start, end = self._current_row(project, table, identifier)
            if table == "items" and rom.read(start + 14, 2) != checkpoint[start + 14:start + 16]:
                return False
            return any((a, b) == (start, end) for _, a, b in self._table_locations(table, identifier))
        except (AttributeError, KeyError, RomError):
            return False

    def _current_locations(self, project, table, identifier):
        if table in _TABLE_ROWS:
            try:
                yield _TABLE_ROWS[table], *self._current_row(project, table, identifier)
            except (AttributeError, KeyError, RomError):
                pass
        if table == "engine_move_effects":
            if location := move_effect_script_slot(project.rom, identifier):
                cell, entry = location
                yield f"效果脚本指针 · 指向 0x{entry:08X}", cell, cell + 4
        if table == "items":
            try:
                art, palette = item_icon_spans(project, identifier)
            except (ResourceError, RomError):
                pass
            else:
                yield IMAGE_ROLES["item_art"] + "数据", *art
                yield IMAGE_ROLES["item_palette"] + "数据", *palette
        if table == "species" and (resources := getattr(project, "resources", None)):
            for kind in (*RESOURCE_TABLES, "icon_palette"):
                try:
                    asset = (resources._icon_palette_reference(identifier) if kind == "icon_palette"
                             else resources._asset(identifier, kind))
                except (ResourceError, RomError):
                    continue
                yield IMAGE_ROLES[kind] + "数据", asset["offset"], asset["offset"] + asset["size"]

    def record(self, table, identifier, matches, *, project=None, checkpoint=None):
        spans = self.tables.get(table, ())
        references = self.references.get((table, identifier), ())
        images = self.images.get((table, identifier), ())
        if not spans and not references and not images:
            return None
        if project is not None and not matches and checkpoint is None:
            return {"href": self.href(table), "matches": False, "locations": [], "currentLocations": [],
                    "message": "当前工程尚未通过 next108 编号核验，可按资料表查看标准版。"}
        locations = list(self._table_locations(table, identifier))
        locations.extend((row["label"], row["start"], row["end"])
                         for row in sorted(references, key=lambda row: not row.get("effectDispatch")))
        ordered_images = sorted(images, key=lambda image: _IMAGE_LINK_ORDER.get(image[0], len(IMAGE_ROLES)))
        image_ranges = {}
        for role, start, end in ordered_images:
            if role in IMAGE_ROLES:
                image_ranges.setdefault((start, end), []).append(IMAGE_ROLES[role])
        image_locations = [("、".join(roles) + "数据", start, end)
                           for (start, end), roles in image_ranges.items()]
        locations = image_locations + locations
        main = _MAIN_ROWS.get(table)
        locations.sort(key=lambda location: location[0] != main)
        by_extent = {}
        for label, start, end in locations:
            by_extent.setdefault((start, end), label)
        current = (self._current_locations(project, table, identifier)
                   if not matches and checkpoint is not None else ())
        result = {
            "href": self.href(table, identifier if locations else None),
            "matches": matches,
            "locations": [{"label": label, "start": start, "end": end, "scope": "reference",
                           "href": self.href(table, identifier, start)}
                          for (start, end), label in by_extent.items()],
            "currentLocations": [{"label": label, "start": start, "end": end, "scope": "current"}
                                 for label, start, end in current],
        }
        if not locations:
            result["message"] = "next108 地址图的单独条目尚无标注。"
        return result


def load_rom_map(path=None):
    if path is None:
        path = files(__package__).joinpath("data", "next108_rom_map.json")
    try:
        report = json.loads(path.read_bytes())
        if report["rom"]["sha256"] == report["editor"]["sha256"]:
            return RomMap(report)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None
