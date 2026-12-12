"""Classify and preview read-only forms from the working ROM."""

from collections import defaultdict
from dataclasses import dataclass
import struct
from unicodedata import normalize

from .adapters import decode_text
from .gui_choices import TYPE_NAMES
from .resources import ResourceError, decode_4bpp_tiles, decode_bgr555_palette, encode_indexed_png
from .validation import reuse_rom_proofs


# These slots are the original native Gigantamax appearances. An entry
# also needs its corresponding native return edge before it is labeled.
GIGANTAMAX_SLOTS = range(252, 277)
EVO_ROW = struct.Struct("<BBHHH")
# Pair native slots with national numbers before assigning a familiar form name.
REGIONAL_FORMS = {
    "阿罗拉的样子": dict(zip(range(856, 874), (19, 20, 26, 27, 28, 37, 38, 50, 51, 52, 53, 74, 75, 76, 88, 89, 103, 105))),
    "伽勒尔的样子": {1028: 79, 1029: 80, 1030: 199, 1031: 146, 1032: 145, 1033: 144, 1080: 562, 1081: 122,
                  1082: 618, 1083: 110, 1084: 222, 1101: 263, 1102: 264, 1104: 77, 1105: 78, 1107: 52, 1108: 83},
    "洗翠的样子": {893: 706, 894: 724, 895: 157, 896: 503, 1002: 705, 1015: 211, 1017: 570, 1018: 571, 1019: 58,
                 1020: 59, 1021: 100, 1022: 101, 1064: 628, 1096: 713, 1175: 549},
}
NAMED_FORMS = {
    798: (745, "白昼的样子"), 970: (745, "黑夜的样子"), 998: (745, "黄昏的样子"),
    603: (550, "红条纹的样子"), 966: (550, "蓝条纹的样子"), 989: (550, "白条纹的样子"),
    574: (521, "雄性"), 1065: (521, "雌性"), 721: (668, "雄性"), 999: (668, "雌性"),
    731: (678, "雄性"), 964: (678, "雌性"), 1085: (876, "雄性"), 1178: (876, "雌性"),
    891: (902, "雄性"), 892: (902, "雌性"),
}
# shortcut: skip verified stock dex aliases, revisit if the native dex mapping changes.
DEX_ALIASES = {
    990: (25, "化石雷鸟"), 991: (25, "化石巨龙"), 992: (25, "化石鳃鱼"), 993: (25, "化石海兽"),
    1062: (586, "狃拉"),
}
TYPED_FORMS = {493: range(874, 891), 773: range(1040, 1057)}
TYPE_FORM_NAMES = tuple(name for identifier, name in sorted(TYPE_NAMES.items()) if identifier)


def _family_dex(identifier, record):
    number = record.get("national_dex")
    return None if DEX_ALIASES.get(identifier) == (number, record.get("name")) else number


def known_form_kind(identifier, record):
    dex = record.get("national_dex")
    for name, forms in REGIONAL_FORMS.items():
        if identifier in forms and forms[identifier] == dex:
            return name
    if identifier in NAMED_FORMS and NAMED_FORMS[identifier][0] == dex:
        return NAMED_FORMS[identifier][1]
    if (forms := TYPED_FORMS.get(dex)) is not None and identifier in forms:
        return f"{TYPE_FORM_NAMES[identifier - forms.start]}属性形态"
    return ""


@dataclass(frozen=True)
class Form:
    species: int
    name: str
    kind: str
    label: str
    paired_art: tuple[str, int] | None = None


class FormIndex:
    def __init__(self, adapter, records):
        self.records = {identifier: entry for identifier, entry in records.items()
                        if identifier not in (0, 412) and entry.get("name")}
        self.dex_groups = defaultdict(set)
        self.related = defaultdict(set)
        self.kinds = {}
        self.projections = defaultdict(dict)
        for identifier, entry in self.records.items():
            if number := _family_dex(identifier, entry):
                self.dex_groups[number].add(identifier)
            if kind := known_form_kind(identifier, entry):
                self.kinds[identifier] = kind

        table = adapter.tables.get("evolutions")
        if table is None:
            return
        data = adapter.rom.read(table["offset"], table["count"] * table["stride"])
        for source in self.records:
            if source >= table["count"]:
                continue
            start = source * table["stride"]
            source_number = self.records[source].get("national_dex")
            for method, _, param, target, _ in EVO_ROW.iter_unpack(data[start:start + table["stride"]]):
                if target not in self.records:
                    continue
                if target == source:
                    if method == 0xFB and hasattr(adapter.rom, "allocations"):
                        stone = self._item_name(adapter, param)
                        self._add_projection(source, stone)
                    continue
                if method not in (0xFA, 0xFB, 0xFC, 0xFD, 0xFF):
                    continue
                target_number = self.records[target].get("national_dex")
                if source_number and target_number and source_number != target_number:
                    continue
                self.related[source].add(target)
                self.related[target].add(source)
                if method == 0xFF and source in GIGANTAMAX_SLOTS:
                    self.kinds[source] = "超极巨化"
                elif method in (0xFB, 0xFC):
                    if target in GIGANTAMAX_SLOTS:
                        continue
                    branch = (self._branch(self._item_name(adapter, param), self.records[target]["name"])
                              if method == 0xFB else "")
                    self.kinds.setdefault(target, f"超级进化{branch}")
                elif method == 0xFD:
                    self.kinds.setdefault(target, "原始回归")
                elif method == 0xFA:
                    self.kinds.setdefault(target, "究极爆发")

    @staticmethod
    def _item_name(adapter, identifier):
        row = adapter.tables.get("items")
        if not row or not 0 < identifier < row["count"]:
            return ""
        return decode_text(adapter.rom.read(row["offset"] + identifier * row["stride"], 14))

    @staticmethod
    def _branch(*names):
        for name in names:
            suffix = normalize("NFKC", name).rstrip().upper()[-1:]
            if suffix in ("X", "Y", "Z"):
                return f" {suffix}"
        return ""

    def _add_projection(self, identifier, stone):
        from . import native_mega_baxcalibur_art as baxcalibur, native_mega_profile_art as profile
        from . import native_mega_raichu_art as raichu, native_tatsugiri_pose as tatsugiri

        kind = "超级进化"
        branch = self._branch(stone)
        if identifier == raichu.SPECIES and branch in (" X", " Y"):
            key, row = "mega_raichu_rows", int(branch == " Y")
            kind += branch
        elif identifier == tatsugiri.SPECIES:
            key, row = "mega_tatsugiri_rows", 0
        elif identifier == baxcalibur.SPECIES:
            key, row = "mega_baxcalibur_rows", 0
        else:
            art = profile.PROFILES.get(identifier)
            if art is None:
                art = next((entry for entry in profile.PROFILES.values() if entry.get("alias") == identifier), None)
            if art is None:
                return
            key, row = f"mega_{art['name']}_rows", 0
        name = self.records[identifier]["name"]
        label = f"{kind} · {name} [共用物种编号 {identifier}]"
        self.projections[identifier][label] = Form(identifier, name, kind, label, (key, row))

    def family(self, identifier):
        if identifier not in self.records:
            return ()
        members = set()
        pending = [identifier]
        while pending:
            species = pending.pop()
            if species in members:
                continue
            members.add(species)
            entry = self.records[species]
            related = self.related[species] | self.dex_groups.get(_family_dex(species, entry), set())
            pending.extend(related - members)
        ordinary = min((species for species in members if species not in self.kinds), default=None)
        ordered = sorted(members, key=lambda species: (
            species != ordinary, self.kinds.get(species, "其他形态"), species,
        ))
        forms = []
        for species in ordered:
            kind = self.kinds.get(species, "常规形态" if species == ordinary else "其他形态")
            name = self.records[species]["name"]
            forms.append(Form(species, name, kind, f"{kind} · {name} [物种编号 {species}]"))
            forms.extend(self.projections[species].values())
        return tuple(forms)


def _projected_art(rom, key, index):
    from . import native_mega_baxcalibur_art as baxcalibur, native_mega_profile_art as profile
    from . import native_mega_raichu_art as raichu, native_mega_tatsugiri_art as tatsugiri
    from . import native_ogerpon_mask_art as art

    # The working project has already checked ownership. Read the matching
    # directory to avoid revalidating every alternate art dependency in the UI.
    module = {"mega_raichu_rows": raichu, "mega_tatsugiri_rows": tatsugiri,
              "mega_baxcalibur_rows": baxcalibur}.get(key, profile)
    markers = (module.MAGIC, tatsugiri.CANONICAL_MAGIC) if module is tatsugiri else (module.MAGIC,)
    expected_species = (next(ident for ident, entry in profile.PROFILES.items()
                             if f"mega_{entry['name']}_rows" == key) if module is profile else None)
    size = module.DIRECTORY.size
    rows = set()
    for start, end in rom.allocations:
        if end - start <= size or rom.read(end - size, 8) not in markers:
            continue
        values = module.DIRECTORY.unpack(rom.read(end - size, size))
        if expected_species is None:
            rows.add(values[2])
        elif expected_species == values[1]:
            rows.add(values[3])
    if len(rows) > 1:
        with reuse_rom_proofs(rom):
            active = art._owner(rom).get(key)
        rows = {active} if active else set()
    if not rows:
        raise ResourceError("此形态缺少战斗用精灵图。")
    return art._paired_art(rom, dict(rom.allocations), rows.pop() + index * 2 * art.ROW.size)


def preview_form(project, form, kind, shiny, paired_art):
    if form.paired_art is None:
        return project.resources.preview_image(form.species, kind, shiny=shiny, first_frame=True)
    if form.paired_art not in paired_art:
        paired_art[form.paired_art] = _projected_art(project.rom, *form.paired_art)
    front, back, ordinary, alternate = paired_art[form.paired_art]
    pixels = decode_4bpp_tiles(front if kind == "front_sprite" else back, 64, 64)
    return encode_indexed_png(pixels, decode_bgr555_palette(alternate if shiny else ordinary), transparent_index=0)
