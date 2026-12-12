"""Read the installed teaching extensions after their native ownership checks."""

from collections import defaultdict
from dataclasses import dataclass
import struct
from types import SimpleNamespace

from .rom import GBA_BASE, RomError


@dataclass(frozen=True)
class FormLearnset:
    name: str
    levels: tuple
    egg: tuple | None
    compatibility: dict
    reminders: tuple | None
    mirror_herb: tuple = ()


def _mask_moves(mask, catalog):
    return (move for slot, move in enumerate(catalog) if mask >> slot & 1)


def _champions_reminders(rom, champions, owner):
    if "final_link" not in owner:
        yield from struct.iter_unpack("<HH", champions.table_data(rom, owner["table"])[:-4])
        return
    payloads = [champions._ma_payload(champions.ma_rows())]
    if owner.get("mapped"):
        payloads.append(champions._mapped_payload(champions.ma_profiles()))
    if owner.get("sv"):
        payloads.append(champions.sv_payload())
    if owner.get("md"):
        payloads.append(champions._mapped_payload(champions.md_profiles()))
    address = owner["table"]
    for payload in payloads:
        sections, link = champions._linked_regions(rom, address, payload)
        for _, data in sections:
            yield from struct.iter_unpack("<HH", data[:-8])
        address = link - GBA_BASE


def _saved_forms(project, bundle, cell, champions):
    from . import native_tauros_form as tauros, native_tauros_teaching as teaching

    rom = project.rom
    _, _, sections = teaching.unwrap(
        project, rom.pointer(bundle + cell) - 1, rom.pointer(champions.LEGAL_FIELD) - 1
    )
    if not sections:
        return {}
    data = sections[0][1]
    signature, _, _ = teaching.TRAILER.unpack(data[-teaching.TRAILER.size:])
    has_bloodmoon = signature != teaching.MAGIC
    has_wooper = signature == teaching.WOOPER_MAGIC
    masks, gaps = teaching._tables(project.adapter, bloodmoon=has_bloodmoon, wooper=has_wooper)
    recall = [(move, forms) for move, forms, route in struct.iter_unpack("<HBB", gaps) if route == teaching.RECALL]

    def profile(name, index, levels, egg=None, mirror_herb=()):
        compatible = {}
        for source, packed in masks.items():
            bits = int.from_bytes(packed[index * 16:(index + 1) * 16], "little")
            size = 128 if source == "tm" else 127
            compatible[source] = tuple(bool(bits >> slot & 1) for slot in range(size))
        return FormLearnset(
            name, levels, egg, compatible, tuple(move for move, forms in recall if forms >> index & 1), mirror_herb
        )

    names = ("帕底亚斗战种", "帕底亚火炽种", "帕底亚水澜种")
    forms = {
        tauros.SPECIES: tuple(
            profile(name, index, tuple(struct.iter_unpack("<HB", levels[:-3])))
            for index, (name, levels) in enumerate(zip(names, tauros.learnsets(), strict=True))
        )
    }
    if has_bloodmoon:
        from . import native_bloodmoon_ursaluna as bloodmoon, native_mirror_herb_learning as mirror
        from .official_rules import legacy_view

        mirror_moves = ()
        with legacy_view(rom):
            mirror_owner = mirror._owner(project)
        if mirror_owner:
            _, _, handler, _ = mirror_owner
            learn = rom.pointer(handler + len(mirror._party(0)) - 8) - 1
            operand = mirror._learn(0).index(struct.pack("<I", mirror.EGG_MOVES | 1))
            if rom.pointer(learn + operand) + GBA_BASE != mirror.EGG_MOVES | 1:
                mirror_moves = bloodmoon.EGG_MOVES
        forms[bloodmoon.SPECIES] = (
            profile("赫月", 3, tuple((move, level) for _, level, move in bloodmoon.MOVES), (), mirror_moves),
        )
    if has_wooper:
        from . import native_paldean_wooper as wooper, native_paldean_wooper_teaching as paldea

        if not wooper.routes(rom):
            raise RomError("Saved Paldean Wooper move route is absent")
        forms[paldea.SPECIES] = (profile("帕底亚的样子", 4, paldea.LEVEL_MOVES, paldea.EGG_MOVES),)
    return forms


def read_extensions(adapter):
    """Return immutable move profiles, never interpreting unknown native hooks."""
    if getattr(adapter, "id", None) != "ultimate-emerald-55":
        return {}, {}
    from . import teaching_extra as extra, teaching_legacy as legacy

    rom = adapter.rom
    hook = 0x6E0B8
    if rom.read(hook, 4) == extra.HOOKS[hook]:
        return {}, {}
    project = SimpleNamespace(rom=rom, adapter=adapter, egg_expansion=getattr(adapter, "egg_expansion", None))
    issues = extra.validate(project)
    if issues:
        raise RomError(issues[0]["message"])
    native_catalog, native_bits = extra._data()
    bundle = rom.pointer(hook) - 257
    bit_reference = extra.READER.index(struct.pack("<I", 0x09F10400))
    bits_offset = rom.pointer(bundle + 104 + bit_reference)
    packed_bits = int.from_bytes(rom.read(bits_offset, len(native_bits)), "little")
    catalog = struct.unpack("<51H", rom.read(bundle, len(native_catalog)))
    results = defaultdict(list)
    for index in range(120):
        mask = packed_bits >> (51 * index) & ((1 << 51) - 1)
        results[1200 + index].extend(_mask_moves(mask, catalog))

    forms = {}
    if (legacy.ADDRESS, legacy.ADDRESS + legacy.SIZE) in rom.allocations:
        catalog = struct.unpack("<13H", rom.read(legacy.ADDRESS + 272, 26))
        indices = rom.read(legacy.SPECIES, 1200 * 28)[27::28]
        for index, slot in enumerate(indices):
            mask, = struct.unpack("<H", rom.read(legacy.ADDRESS + 300 + slot * 2, 2))
            results[index].extend(_mask_moves(mask, catalog))
        from . import champions_md_learnsets as champions

        layout = champions._old_layout(rom)
        _, cell, expected_bundle, _ = layout
        if rom.read(bundle + cell, 4) != expected_bundle[cell:cell + 4]:
            owner = champions._owner(project, *layout)
            for species, move in _champions_reminders(rom, champions, owner):
                results[species].append(move)
            forms = _saved_forms(project, bundle, cell, champions)
    from . import native_oinkologne_form as oinkologne

    if oinkologne._owner(rom):
        female = oinkologne._learnset_rows()[1]
        levels = tuple(struct.iter_unpack("<HB", female[:-3]))
        forms[oinkologne.SPECIES] = (FormLearnset("雌性", levels, None, {}, None),)
    return {species: tuple(dict.fromkeys(moves)) for species, moves in results.items() if moves}, forms
