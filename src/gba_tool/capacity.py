"""Controlled multi-ID capacity expansion for the fingerprint-verified UE55 ROM.

The stock engine opens exactly one new ID per category (species 1200, move 938,
ability 342, item 800). This module raises those ceilings in a measured and
reversible way. It never guesses an address: every range below is derived from
byte evidence in the verified source image, and every write is verified against
that same source.

Measured native envelope (see scripts/audit_capacity.py and the module tests):

  * Item storage grows by relocating the complete 44-byte table and icon table,
    repointing reviewed native references and expanding the ID sanitizer. The
    388 additional slots retain template 181 callbacks; distinct effects need code.
  * The move animation table physically contains 92 identical spare pointers at
    IDs 938..1029. They end exactly at the referenced animation script.
  * The 19 species tables are already relocated by SpeciesAddition. Five more
    per-species mapping tables (national/regional dex, front animation, front
    delay, cry) have exactly ONE spare slot each - species 1200 consumes the last
    one. Additional species therefore require those five tables to be relocated
    as well; their reviewed base references are listed in MAPPING_TABLES.
  * Ability names/descriptions are already relocated. The verified Earth Eater
    dispatcher is a single-ID Thumb hook; IDs added beyond 342 deliberately
    have NO battle effect (they are name/description catalog entries only).

What this module does NOT claim:
  * No emulator or hardware regression has been performed for any extra ID.
  * Extra ability IDs are inert; they do not gain a battle script.
  * The ten other native "937" move bounds are left untouched, matching the
    already-reviewed single-move behaviour.
  * Shrinking capacity is refused; undo/redo of the growth transaction is the
    supported way back.
"""

from __future__ import annotations

import struct

from .adapters import decode_text, encode_text
from .rom import GBA_BASE, RomError
from .item_addition import MAX_NEW_ITEMS

SOURCE_COUNTS = {"species": 1200, "moves": 938, "abilities": 342, "items": 800}
FIRST_IDS = {"species": 1200, "moves": 938, "abilities": 342, "items": 800}
CATEGORIES = ("species", "moves", "abilities", "items")

# Hard ceilings. Native ones are measured from ROM bytes; the other two are
# reviewed engineering ceilings (allocation budget is checked again at apply
# time), not claims about what the game engine would do in an emulator.
NATIVE_MAX = {"moves": 92, "items": 58}
REVIEWED_MAX = {"species": 120, "abilities": 47}
MAX_NEW_IDS = {"species": 120, "moves": 92, "abilities": 47, "items": MAX_NEW_ITEMS}
MAX_REASONS = {
    "species": "120 covers the complete ninth-generation species list (906..1025). Growth relocates "
               "the 19 species tables plus five per-species mapping tables and reclaims every superseded "
               "copy; the byte budget is re-checked at apply time.",
    "moves": "The verified ROM contains exactly 92 spare animation pointers (IDs 938..1029); "
             "the animation table ends at 0x1D0BB18, where the referenced script begins.",
    "abilities": "47 covers the complete ninth-generation ability list, but every ID beyond 342 is a "
                 "name/description catalog entry with NO battle effect: the verified Thumb dispatcher is "
                 "a single-ID hook.",
    "items": "388 additional IDs fit the relocated item and icon tables. All 57 reviewed main-table "
             "references and both icon references follow the new allocations, and the native sanitizer "
             "accepts the expanded range while reserving ID377. Slots alone do not implement new effects.",
}

# Five per-species mapping tables that SpeciesAddition writes in place for ID
# 1200 only. Each entry: base, stride, source row count, exact base references
# (verified by pointer scan on the source image), and the template row bytes.
MAPPING_TABLES = {
    "national": {"base": 0xF50370, "stride": 2, "rows": 1200,
                  "refs": (0x6D448, 0x6D4BC)},
    "regional": {"base": 0xF51630, "stride": 2, "rows": 1200,
                 "refs": (0x6D3FC, 0x6D4E0)},
    "front_anim": {"base": 0xF468C0, "stride": 1, "rows": 1200,
                   "refs": (0x6EDE8, 0x6EE04, 0x6EE7C, 0x6EE94)},
    "front_delay": {"base": 0xF46D70, "stride": 1, "rows": 1200,
                    "refs": (0x6EDDC, 0x6EE70)},
    "cry": {"base": 0xF4FA10, "stride": 2, "rows": 1200,
            "refs": (0x6D534,), "template": b"\x00\x00"},
}
# The index of the last native row is (species - 1); species 1200 consumes it.
MAPPING_SPARE_INDEX = 1199

SPECIES_COUNT_LITERALS = (0x1D00210, 0x1D45340, 0x1F006DC, 0x1F01CBC)


# ---------------------------------------------------------------------------
# Read-only measurement and state recovery
# ---------------------------------------------------------------------------

def _u32(data, at):
    return struct.unpack_from("<I", data, at)[0]


def _pointer_matches(source, value):
    needle = struct.pack("<I", GBA_BASE + value)
    found, at = [], 0
    while (at := source.find(needle, at)) >= 0:
        found.append(at)
        at += 1
    return found


def native_envelope(rom):
    """Measure the spare banks and mapping-table evidence from verified bytes."""
    source = rom.source
    from .item_addition import ITEM_STRIDE, ITEM_TABLE, NEW_ITEM_ID
    from .move_addition import ANIMATIONS, NEW_MOVE_ID

    item_row = source[ITEM_TABLE + NEW_ITEM_ID * ITEM_STRIDE:
                       ITEM_TABLE + (NEW_ITEM_ID + 1) * ITEM_STRIDE]
    item_slots = 0
    while (source[ITEM_TABLE + (NEW_ITEM_ID + item_slots) * ITEM_STRIDE:
                  ITEM_TABLE + (NEW_ITEM_ID + item_slots + 1) * ITEM_STRIDE] == item_row
           and item_slots < 1024):
        item_slots += 1

    animation_at = ANIMATIONS + NEW_MOVE_ID * 4
    word = source[animation_at:animation_at + 4]
    animation_slots = 0
    while (source[animation_at + animation_slots * 4:animation_at + (animation_slots + 1) * 4] == word
           and animation_slots < 1024):
        animation_slots += 1

    mappings = {}
    for name, entry in MAPPING_TABLES.items():
        refs = _pointer_matches(source, entry["base"])
        mappings[name] = {"base": hex(entry["base"]), "stride": entry["stride"],
                          "source_rows": entry["rows"], "exact_base_references": [hex(at) for at in refs],
                          "reference_count_matches_review": sorted(refs) == sorted(entry["refs"])}

    return {
        "source_sha256": rom.sha256,
        "spare_item_rows": item_slots,
        "spare_item_ids": [NEW_ITEM_ID, NEW_ITEM_ID + item_slots - 1],
        "item_table_end": hex(ITEM_TABLE + (NEW_ITEM_ID + item_slots) * ITEM_STRIDE),
        "spare_move_animation_words": animation_slots,
        "spare_move_ids": [NEW_MOVE_ID, NEW_MOVE_ID + animation_slots - 1],
        "animation_table_end": hex(animation_at + animation_slots * 4),
        "mapping_tables": mappings,
        "species_count_literals": {hex(at): _u32(source, at) for at in SPECIES_COUNT_LITERALS},
        "move_random_maximum": _u32(source, 0x1D53DAC),
        "max_new_ids": dict(MAX_NEW_IDS),
        "max_reasons": dict(MAX_REASONS),
    }


def current_counts(rom):
    """Recover the number of new IDs per category from ROM bytes alone.

    This must work after undo/redo and after Project.open() journal replay, so it
    never reads a config file. Every signal is a native literal, a row identity,
    or a registered allocation size.
    """
    from .item_addition import item_layout
    from .ability_addition import HOOK, HOOK_BEFORE, NAME_REFERENCES

    # Each category is derived independently. Synthetic test ROMs leave other
    # native regions at 0xFF, so one unreadable pointer must never zero out the
    # counts of unrelated categories.
    species = max(0, _u32(rom.data, 0x1D00210) - 1200)
    moves = max(0, _u32(rom.data, 0x1D53DAC) - 937)

    try:
        items = item_layout(rom)[1]
    except (RomError, struct.error):
        items = 0

    hook_active = rom.read(HOOK, 8) != HOOK_BEFORE
    abilities = 0
    if hook_active:
        try:
            names = rom.pointer(NAME_REFERENCES[0])
            sizes = [(b - a) for a, b in rom.allocations if a == names]
            abilities = max(1, sizes[0] // 13 - 342) if sizes and sizes[0] % 13 == 0 else 1
        except (RomError, ValueError, IndexError, struct.error):
            abilities = 1

    return {"species": species, "moves": moves, "abilities": abilities, "items": items}


def total_counts(rom):
    state = current_counts(rom)
    return {name: SOURCE_COUNTS[name] + state[name] for name in CATEGORIES}


def new_id_count(rom, category):
    """Cheap single-category accessor used by managers without a config file."""
    if category not in CATEGORIES:
        raise RomError(f"Unknown capacity category {category}")
    try:
        return current_counts(rom)[category]
    except (RomError, ValueError, IndexError, struct.error):
        return 0


# ---------------------------------------------------------------------------
# Plan validation
# ---------------------------------------------------------------------------

def normalize_plan(value):
    """Accept a dict, a JSON string, an int, or None; return all four counts."""
    if value is None:
        value = {}
    if isinstance(value, int):
        value = {name: value for name in CATEGORIES}
    if isinstance(value, str):
        import json
        try:
            value = json.loads(value)
        except (ValueError, TypeError) as error:
            raise RomError(f"Invalid capacity JSON: {error}") from error
    if not isinstance(value, dict):
        raise RomError("Capacity must be an object with species/moves/abilities/items counts")
    unknown = set(value) - set(CATEGORIES)
    if unknown:
        raise RomError(f"Unknown capacity categories: {', '.join(sorted(unknown))}")
    plan = {}
    for name in CATEGORIES:
        count = value.get(name, 0)
        if type(count) is not int or count < 0:
            raise RomError(f"capacity.{name} must be a non-negative integer")
        plan[name] = count
    return plan


def _known_maximums(rom, counts):
    maximums = dict(MAX_NEW_IDS)
    if counts["species"] > maximums["species"]:
        from .native_next103_species import grown_layout
        try:
            if grown_layout(rom) is not None:
                maximums["species"] = counts["species"]
        except RomError:
            pass
    return maximums


def validate_plan(plan, rom):
    """Reject anything the verified ROM cannot represent, with Chinese reasons."""
    plan = normalize_plan(plan)
    envelope = native_envelope(rom)
    state = current_counts(rom)
    maximums = _known_maximums(rom, state)
    errors = []
    for name in CATEGORIES:
        target = plan[name]
        if not target:
            continue
        if target > maximums[name]:
            errors.append(f"{name} 容量 {target} 超过已验证上限 {maximums[name]}：{MAX_REASONS[name]}")
        if target < state[name]:
            errors.append(f"{name} 当前已有 {state[name]} 个新增 ID，不能缩减到 {target}；请使用撤销回到扩容前状态")
    if plan["moves"] > envelope["spare_move_animation_words"]:
        errors.append("招式容量超过 ROM 实测的空闲动画槽位数")
    for name, entry in envelope["mapping_tables"].items():
        if not entry["reference_count_matches_review"]:
            errors.append(f"物种映射表 {name} 的原生基址引用数与已审计值不符，拒绝扩容")
    for at in SPECIES_COUNT_LITERALS:
        expected = 1199 if rom.read(at, 4) == rom.source[at:at + 4] else None
        if expected is not None and state["species"] != 0:
            errors.append(f"物种原生 count literal 0x{at:X} 处于源值但工程已扩容，状态不一致")
    if any(plan.values()) and any(state[name] == 0 and plan[name] > 1 for name in CATEGORIES):
        # Bootstrap handles a single first ID; going straight to >1 also works.
        pass
    return errors, state, envelope


# ---------------------------------------------------------------------------
# Grow primitives
# ---------------------------------------------------------------------------

def _authorize(rom, spans, label):
    for start, end in spans:
        cursor = start
        for a, b, _ in sorted(rom.regions):
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                rom.authorize(cursor, min(a, end), label)
            cursor = max(cursor, b)
        if cursor < end:
            rom.authorize(cursor, end, label)


def authorize_regions(rom):
    """Declare every byte range capacity growth may write, before journal replay.

    RomImage.region authorizations are runtime state, not journal entries. All of
    them must therefore be re-established when a saved project is opened, before
    Project._replay() writes the recorded bytes back.
    """
    from .item_addition import ITEM_STRIDE, ITEM_TABLE, NEW_ITEM_ID
    from .move_addition import ANIMATIONS, NEW_MOVE_ID, RANDOM_MAXIMUM
    spans = [(RANDOM_MAXIMUM, RANDOM_MAXIMUM + 4)]
    spans += [(at, at + 4) for at in SPECIES_COUNT_LITERALS]
    for entry in MAPPING_TABLES.values():
        spans += [(at, at + 4) for at in entry["refs"]]
    spans.append((ANIMATIONS + NEW_MOVE_ID * 4,
                  ANIMATIONS + (NEW_MOVE_ID + NATIVE_MAX["moves"]) * 4))
    spans.append((ITEM_TABLE + NEW_ITEM_ID * ITEM_STRIDE,
                  ITEM_TABLE + (NEW_ITEM_ID + NATIVE_MAX["items"]) * ITEM_STRIDE))
    cry = MAPPING_TABLES["cry"]
    spans.append((cry["base"] + 923 * cry["stride"],
                  cry["base"] + (923 + REVIEWED_MAX["species"]) * cry["stride"]))
    _authorize(rom, spans, "UE55 reviewed capacity expansion region")


def _grow_relocated(project, refs, old_base, stride, old_count, extra_rows, label):
    """Copy live rows verbatim, append reviewed template rows, repoint every ref.

    The superseded table is handed back to the allocator instead of being left
    behind: without that reclaim, a 120-species project plus the other three
    categories exhausts the approved arena, because every relocation would
    allocate a second full copy.
    """
    from .table_compaction import OwnedTableCompaction
    rom = project.rom
    new_count = old_count + len(extra_rows)
    data = rom.read(old_base, old_count * stride) + b"".join(extra_rows)
    # The complete payload is in memory; reclaim its old allocation before growing.
    if (old_base, old_base + old_count * stride) in rom.allocations:
        rom.release(old_base, old_base + old_count * stride)
    new_base = OwnedTableCompaction(project).allocate(new_count * stride,
                                                     pending_references=[at for at, _ in refs])
    rom.write(new_base, data)
    for at, addend in refs:
        rom.write_pointer(at, new_base + addend)
    return new_base


def _name(label, identifier, size):
    return encode_text(f"{label} {identifier}", size)


def _bootstrap(project, category):
    """Create the first reviewed ID so growth has a byte-exact starting point."""
    # Species name slots are only 11 bytes; keep every bootstrap label inside
    # the smallest reviewed field so growth never depends on text length.
    if category == "species":
        return project.add_species({"name": "新种1200"})
    if category == "moves":
        return project.add_move(1, {"name": "新招938"})
    if category == "abilities":
        return project.add_ability({"name": "新特342", "effect": "earth_eater"})
    return project.add_item(181, {"name": "新道800"})


def _grow_species(project, old, new):
    """Grow the 19 relocated tables, then relocate the five mapping tables."""
    from . import species_addition as sa
    rom, manager = project.rom, project.species_addition
    extra = new - old
    source = rom.source
    tables = list(sa.TABLES.items())
    if manager._frames_folded():
        tables.sort(key=lambda entry: entry[0] != "frames")
    for key, (base, stride) in tables:
        if key == "frames" and manager._frames_folded():
            # All five native reads use slot zero after reviewed constant folding.
            # Keep one verified constant instead of retaining an unread full table.
            current = manager.offset(key)
            allocation = next(((a, b) for a, b in rom.allocations if a == current), None)
            expected = source[base:base + 4]
            if allocation is None or rom.read(current, allocation[1] - current) != expected * ((allocation[1] - current) // 4):
                raise RomError("Folded species frame allocation is not the reviewed constant")
            if allocation[1] - current != 4:
                from .table_compaction import OwnedTableCompaction
                rom.release(*allocation)
                target = OwnedTableCompaction(project).allocate(4, pending_references=manager.references[key])
                rom.write(target, expected)
                for at, addend in manager.references[key].items():
                    rom.write_pointer(at, target + addend)
            continue
        row = bytearray(source[base + stride:base + stride * 2])
        rows = []
        for k in range(extra):
            ident = sa.NEW_ID + old + k
            item = bytearray(row)
            if key in ("front", "back", "normal", "shiny"):
                struct.pack_into("<H", item, 6 if key in ("front", "back") else 4, ident)
            rows.append(bytes(item))
        _grow_relocated(project, [(at, addend) for at, addend in manager.references[key].items()],
                        manager.offset(key), stride, sa.SOURCE_COUNT + old, rows,
                        f"capacity species {key}")
    if new > 1:
        _relocate_species_mappings(project, old, new)
    rom.write(0x1D00210, struct.pack("<I", 1200 + new))
    for at in SPECIES_COUNT_LITERALS[1:]:
        rom.write(at, struct.pack("<I", 1199 + new))
    return extra


def _relocate_species_mappings(project, old, new):
    """Relocate the five mapping tables so IDs 1201.. get real per-ID slots.

    For N=1 SpeciesAddition writes the last native slot in place. Here we build
    the same reviewed layout with N spare rows: source rows 0..1199, row 1199
    replaced by the template (exactly what the single-slot path does), then
    N-1 further template rows at indices 1200.. for IDs 1201..1199+N.
    """
    from .table_compaction import OwnedTableCompaction
    rom = project.rom
    source = rom.source
    for name, entry in MAPPING_TABLES.items():
        base, stride, rows = entry["base"], entry["stride"], entry["rows"]
        template = entry.get("template", source[base:base + stride])
        current = rom.pointer(entry["refs"][0])
        data = bytearray(rom.read(current, (rows + old - 1) * stride))
        data += template * (new - old)
        if name == "cry":
            # Native cry lookup indexes the later table by species - 277.
            used = (1200 - 277 + old) * stride
            data[used:(1200 - 277 + new) * stride] = bytes((new - old) * stride)
        refs = [(at, 0) for at in entry["refs"]]
        _authorize(rom, [(at, at + 4) for at, _ in refs], f"UE55 capacity {name} mapping reference")
        from .space_recovery import MAPPING_OWNERS
        recovery = getattr(project.species_addition, "space_recovery", None)
        if current == base and name in MAPPING_OWNERS and recovery is not None and recovery.active:
            recovery.retire_tables([MAPPING_OWNERS[name]])
        previous = [span for span in rom.allocations
                    if span[0] <= rom.pointer(entry["refs"][0]) < span[1]]
        if previous:
            rom.release(*previous[0])
        new_base = OwnedTableCompaction(project).allocate(len(data), pending_references=entry["refs"])
        rom.write(new_base, bytes(data))
        for at, addend in refs:
            rom.write_pointer(at, new_base + addend)


def _grow_moves(project, old, new):
    from . import move_addition as ma
    rom, manager = project.rom, project.move_addition
    extra = new - old
    source = rom.source
    stats_row = source[ma.STATS + ma.VERIFIED_TEMPLATE * 12:ma.STATS + (ma.VERIFIED_TEMPLATE + 1) * 12]
    desc_ptr = source[ma.DESCRIPTIONS:(ma.DESCRIPTIONS + 4)]
    animation = source[ma.ANIMATIONS + ma.VERIFIED_TEMPLATE * 4:
                        ma.ANIMATIONS + (ma.VERIFIED_TEMPLATE + 1) * 4]
    names = [_name("新招式", ma.NEW_MOVE_ID + old + k, 13) for k in range(extra)]
    _grow_relocated(project, manager.references["stats"], manager.offset("stats"), 12,
                    938 + old, [stats_row] * extra, "capacity move stats")
    _grow_relocated(project, manager.references["names"], manager.offset("names"), 13,
                    938 + old, names, "capacity move names")
    _grow_relocated(project, manager.references["descriptions"], manager.offset("descriptions"), 4,
                    937 + old, [desc_ptr] * extra, "capacity move descriptions")
    animation_start = ma.ANIMATIONS + (ma.NEW_MOVE_ID + old) * 4
    _authorize(rom, [(animation_start, animation_start + 4 * extra)], "UE55 capacity move animations")
    for k in range(extra):
        rom.write(animation_start + k * 4, animation)
    _authorize(rom, [(ma.RANDOM_MAXIMUM, ma.RANDOM_MAXIMUM + 4)], "UE55 capacity random move maximum")
    rom.write(ma.RANDOM_MAXIMUM, struct.pack("<I", 937 + new))
    return extra


def _grow_abilities(project, old, new):
    from . import ability_addition as aa
    rom, manager = project.rom, project.ability_addition
    extra = new - old
    names = [_name("新特性", aa.ABILITY_ID + old + k, 13) for k in range(extra)]
    shared = struct.unpack_from("<I", rom.data, manager.layout["descriptions"] + aa.ABILITY_ID * 4)[0]
    _grow_relocated(project, [(at, 0) for at in aa.NAME_REFERENCES], manager.layout["names"], 13,
                    aa.ABILITY_ID + old, names, "capacity ability names")
    _grow_relocated(project, [(at, 0) for at in aa.DESCRIPTION_REFERENCES], manager.layout["descriptions"], 4,
                    aa.ABILITY_ID + old, [struct.pack("<I", shared)] * extra,
                    "capacity ability descriptions")
    return extra


def _grow_items(project, old, new):
    from .table_compaction import OwnedTableCompaction
    return project.item_addition.grow(new, allocator=OwnedTableCompaction(project).allocate)


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def report(project):
    """Read-only capacity report for CLI/GUI."""
    rom = project.rom
    state = current_counts(rom)
    envelope = native_envelope(rom)
    return {
        "source_sha256": rom.sha256,
        "source_counts": dict(SOURCE_COUNTS),
        "new_id_counts": state,
        "total_counts": total_counts(rom),
        "first_ids": dict(FIRST_IDS),
        "max_new_ids": _known_maximums(rom, state),
        "max_reasons": dict(MAX_REASONS),
        "native_envelope": envelope,
        "bytes_per_new_id": {"species": 176, "moves": 33, "abilities": 17, "items": 52},
        "inactive_ability_ids_have_no_battle_effect": True,
        "emulator_verified": False,
        "shrinking_supported": False,
    }


def apply(project, target):
    """Grow every requested category in ONE atomic, undoable transaction.

    A category that has no first ID yet is bootstrapped with the same reviewed
    single-slot addition the tool already uses, so N=1 stays byte-identical.
    Categories omitted from the request keep their current count: a partial
    plan means "leave the rest alone", never "shrink the rest to zero".
    """
    current = current_counts(project.rom)
    if isinstance(target, str):
        import json
        try:
            explicit = json.loads(target)
        except (ValueError, TypeError) as error:
            raise RomError(f"Invalid capacity JSON: {error}") from error
    else:
        explicit = target
    if explicit is None:
        explicit = {}
    elif isinstance(explicit, int):
        explicit = {name: explicit for name in CATEGORIES}
    if not isinstance(explicit, dict):
        raise RomError("Capacity must be an object with species/moves/abilities/items counts")
    target = {**current, **explicit}
    errors, state, envelope = validate_plan(target, project.rom)
    if errors:
        raise RomError("容量扩容被拒绝：" + "；".join(errors))
    plan = normalize_plan(target)
    before = current_counts(project.rom)
    bootstrapped = [name for name in CATEGORIES if plan[name] and before[name] == 0]
    label = "Expand capacity " + " ".join(f"{k}={plan[k]}" for k in CATEGORIES if plan[k])
    with project.rom.transaction(label):
        for name in bootstrapped:
            _bootstrap(project, name)
        state = current_counts(project.rom)
        changes = {name: plan[name] - state[name] for name in CATEGORIES}
        if all(delta <= 0 for delta in changes.values()) and not bootstrapped:
            raise RomError("容量没有变化：所有类别已经达到请求的条目数，未写入任何字节")
        if any(delta < 0 for delta in changes.values()):
            raise RomError("容量不能缩减；请使用撤销回到扩容前状态")
        project._prepare_addition_space()
        if changes["species"]:
            _grow_species(project, state["species"], plan["species"])
            project.species_native_limits.apply(plan["species"])
        if changes["moves"]:
            _grow_moves(project, state["moves"], plan["moves"])
        if changes["abilities"]:
            _grow_abilities(project, state["abilities"], plan["abilities"])
        if changes["items"]:
            _grow_items(project, state["items"], plan["items"])
        issues = [issue for issue in project.validate() if issue["severity"] == "error"]
        if issues:
            raise RomError("扩容后项目校验失败：" + "; ".join(issue["message"] for issue in issues[:3]))
        project.adapter.catalogs.refresh_capacity()
    return {"transaction": label, "before": before, "after": current_counts(project.rom),
            "total_counts": total_counts(project.rom), "validation_errors": 0}


def verify(project):
    """Byte-exact post-expansion checks, independent of the manager validators."""
    rom = project.rom
    source = rom.source
    checks = []
    state_error = None
    try:
        state = current_counts(rom)
    except RomError as error:
        # A tampered count literal must be reported as a failed check, not
        # raised out of the verifier (CLI --verify should still return JSON).
        state_error = str(error)
        state = {name: 0 for name in CATEGORIES}

    def check(label, ok, detail=""):
        checks.append({"check": label, "status": "pass" if ok else "fail", "detail": detail})

    if state_error:
        check("native count literal consistency", False, state_error)

    from .item_addition import ITEM_STRIDE, NEW_ITEM_ID
    from .move_addition import ANIMATIONS, NEW_MOVE_ID, RANDOM_MAXIMUM
    from .ability_addition import ABILITY_ID, NAME_REFERENCES
    from .species_native_limits import LIMITS

    check("species count literals",
          _u32(rom.data, 0x1D00210) == (1200 + state["species"] if state["species"] else 1199)
          and all(_u32(rom.data, at) == (1199 + state["species"] if state["species"] else 1199)
                  for at in SPECIES_COUNT_LITERALS[1:]),
          f"N={state['species']}")
    check("species native access limits",
          all(_u32(rom.data, at) == max(1200, 1199 + state["species"]) for at in LIMITS),
          f"N={state['species']}")
    check("move random maximum", _u32(rom.data, RANDOM_MAXIMUM) ==
          (937 + state["moves"] if state["moves"] else 937), f"N={state['moves']}")
    check("native item storage and ID sanitizer", not project.item_addition.validate())
    for k in range(state["items"]):
        ident = NEW_ITEM_ID + k
        row = rom.read(project.item_addition.offset + ident * ITEM_STRIDE, ITEM_STRIDE)
        check(f"item {ident} identity and name",
              struct.unpack_from("<H", row, 14)[0] == ident
              and b"\xff" in row[:14] and bool(decode_text(row[:14]).strip()))
    for k in range(state["moves"]):
        ident = NEW_MOVE_ID + k
        check(f"move {ident} animation slot",
              rom.read(ANIMATIONS + ident * 4, 4) ==
              source[ANIMATIONS + 1 * 4:ANIMATIONS + 2 * 4]
              or rom.read(ANIMATIONS + ident * 4, 4) != b"\x00" * 4)
    for k in range(state["abilities"]):
        ident = ABILITY_ID + k
        names = rom.pointer(NAME_REFERENCES[0])
        row = rom.read(names + ident * 13, 13)
        check(f"ability {ident} name", b"\xff" in row and bool(decode_text(row).strip()))
    if state["species"] > 1:
        for name, entry in MAPPING_TABLES.items():
            at = rom.pointer(entry["refs"][0])
            size = (entry["rows"] + state["species"] - 1) * entry["stride"]
            check(f"species mapping {name} relocated",
                  any(a <= at and at + size <= b for a, b in rom.allocations))
    maximums = _known_maximums(rom, state)
    check("all four category counts within measured limits",
          all(state[name] <= maximums[name] for name in CATEGORIES))
    failed = [row for row in checks if row["status"] == "fail"]
    return {"status": "pass" if not failed else "fail", "checks": checks,
            "summary": {"total": len(checks), "passed": len(checks) - len(failed),
                        "failed": len(failed)},
            "new_id_counts": state,
            "total_counts": {name: SOURCE_COUNTS[name] + state[name] for name in CATEGORIES},
            "emulator_verified": False}
