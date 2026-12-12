"""Relocate the verified next102 species tables for separate Mega species IDs."""

from collections.abc import Mapping
from hashlib import sha256
from functools import lru_cache
import struct

from . import species_addition as species, species_native_limits
from .capacity import MAPPING_TABLES, SPECIES_COUNT_LITERALS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes, _pack


NEXT102_SHA = "69c16455b8b7a22d32b502f430e2aaf3a6dc0bad8f012b6adecafe06701647f7"
FIRST_ID, MAX_NEW = 1320, 64
ROM_SIZE = 0x2000000
LEARNSET_AUX_START, LEARNSET_AUX_END = 0xFD0F60, 0xFD1940
LEARNSET_AUX_BYTES = LEARNSET_AUX_END - LEARNSET_AUX_START
CRY_MAPPING_BIAS = 276
# All spans are in the stock ROM's FF tail, between the next102 allocations.
# Avoid the importer/editor overlay at [0x1F7C9A0, 0x1F82400).
TABLE_BANKS = (
    (0x1FA3FF0, 0x1FB8F1C),
    (0x1FBC5F0, 0x1FC8008),
    (0x1FD58F0, 0x1FF1A24),
    (0x1FF1BF0, 0x2000000),
)
ASSET_BANKS = (
    (0x1F8B260, 0x1F919F8),
    (0x1F9AFF4, 0x1FA2430),
    (0x1FCC6C0, 0x1FD2350),
)
BANKS = tuple(sorted(TABLE_BANKS + ASSET_BANKS))
MOVABLE_TABLES = tuple(name for name in species.TABLES if name != "frames")


def _length(name, total):
    if name in species.TABLES:
        return total * species.TABLES[name][1] + (LEARNSET_AUX_BYTES if name == "level_up" else 0)
    return (total - 1) * MAPPING_TABLES[name]["stride"]


@lru_cache(maxsize=MAX_NEW)
def _plan(total):
    if not FIRST_ID < total <= FIRST_ID + MAX_NEW:
        raise RomError("Next103 species table size exceeds its reviewed tail")
    order = sorted((*MOVABLE_TABLES, *MAPPING_TABLES), key=lambda name: (-_length(name, total), name))
    owners = [{"label": name, "start": 0, "end": _length(name, total)} for name in order]
    placements = _pack(owners, list(TABLE_BANKS))
    if placements is None:
        raise RomError("Next103 native species tables do not fit their reviewed tail")
    return {owner["label"]: start for owner, start in placements}


def _word(data, at):
    return struct.unpack_from("<I", data, at)[0]


def grown_layout(rom):
    """Identify the exact grown layout (also usable for binary-only derivatives)."""
    data = rom.data
    total = _word(data, SPECIES_COUNT_LITERALS[0])
    if not FIRST_ID < total <= FIRST_ID + MAX_NEW:
        return None
    if rom.sha256 != VERIFIED_SHA256 or len(data) != ROM_SIZE:
        raise RomError("Next103 species layout requires the verified source")
    layout = _plan(total)
    count_cells = (*SPECIES_COUNT_LITERALS[1:], *species_native_limits.LIMITS)
    if any(_word(data, at) != total - 1 for at in count_cells):
        raise RomError("Next103 species count and bounds disagree")
    if any(_word(data, entries["refs"][0]) != GBA_BASE + layout[name]
           for name, entries in MAPPING_TABLES.items()):
        raise RomError("Next103 mapping table roots disagree")
    for key, cell in (("species", 0x1BC), ("evolutions", 0x1D0020C),
                      ("species_abilities", 0x1D73A50), ("level_up", 0x693A0)):
        if _word(data, cell) != GBA_BASE + layout[key]:
            raise RomError(f"Next103 {key} root differs")
    return dict(layout)


def approve(project):
    """Grant only the exact FF spans of the verified next102 working image."""
    rom = project.rom
    image = rom.data
    if rom.sha256 != VERIFIED_SHA256 or sha256(image).hexdigest() != NEXT102_SHA:
        raise RomError("Next103 tail grants need the unmodified next102 project")
    for start, end in BANKS:
        expected = b"\xff" * (end - start)
        if rom.source[start:end] != expected or image[start:end] != expected:
            raise RomError(f"Next103 tail {start:#x} differs from the reviewed layout")
        if not any(a == start and b == end and fill == 255 for a, b, fill in rom.free_ranges):
            project.approve_free(start, end, "Verified next102 32 MiB tail, outside game data and modifier bank")


def allocate_asset(project, size, count=47):
    """Place a native stream without claiming the planned table spans."""
    rom = project.rom
    total = FIRST_ID + count
    if type(size) is not int or not 0 < size <= ROM_SIZE:
        raise RomError("Next103 asset storage requires a positive byte size")
    reserved = [(start, start + _length(name, total)) for name, start in _plan(total).items()]
    holes = _holes(BANKS, [*reserved, *rom.allocations])
    starts = sorted((end - aligned, aligned) for start, end in holes
                    if (aligned := (start + 3) & ~3) + size <= end)
    if not starts:
        raise RomError("Next103 tail lacks space for the complete compressed asset")
    return rom.allocate(size, at=starts[0][1])


def _row(rom, name, donor, new_id, source, stride):
    if name == "evolutions":
        return struct.pack("<4H", 0xFF, 0, donor, 0) + bytes(stride - 8)
    if name == "cry":
        # Match the native 0x0806D510 reader and its form-range trampoline.
        # The stored cry is what the old species returns to the sound engine.
        if donor <= 250:
            return struct.pack("<H", donor)
        if donor < CRY_MAPPING_BIAS:
            from .cries import SPECIAL_MAPPING
            return rom.read(SPECIAL_MAPPING + (donor - 251) * stride, stride)
        return rom.read(source + (donor - CRY_MAPPING_BIAS) * stride, stride)
    bias = int(name in MAPPING_TABLES)
    row = rom.read(source + (donor - bias) * stride, stride)
    if name in ("front", "back", "normal", "shiny"):
        at = 6 if name in ("front", "back") else 4
        return row[:at] + struct.pack("<H", new_id) + row[at + 2:]
    return row


def extend(project, donors, rows=None):
    """Install native tables preserving every next102 ID and row."""
    rom, manager = project.rom, project.species_addition
    donors = tuple(donors)
    total = FIRST_ID + len(donors)
    layout = _plan(total)
    if (rom.sha256 != VERIFIED_SHA256 or project.adapter.species_count != FIRST_ID
            or any(type(donor) is not int or not 0 < donor < FIRST_ID for donor in donors)
            or not all((a, b, 255) in rom.free_ranges for a, b in BANKS)):
        raise RomError("Next103 species extension needs approved next102 tables and valid donor IDs")
    frames = manager.offset("frames")
    if not manager._frames_folded() or (frames, frames + 4) not in rom.allocations:
        raise RomError("Next103 expects the existing folded animation frames constant")
    if rows is None:
        rows = {}
    if not isinstance(rows, Mapping) or set(rows) - layout.keys():
        raise RomError("Unknown next103 species row table")
    if any(not isinstance(values, Mapping) or any(not FIRST_ID <= ident < total for ident in values)
           for values in rows.values()):
        raise RomError("Next103 row overrides must address new species only")
    image = bytearray(rom.data)
    for start, end in BANKS:
        image[start:end] = b"\xff" * (end - start)
    if sha256(image).hexdigest() != NEXT102_SHA:
        raise RomError("Next103 species extension needs the reviewed next102 table preimages")

    snapshots = {}
    for name in layout:
        if name in species.TABLES:
            _, stride = species.TABLES[name]
            source = manager.offset(name)
            refs = manager.references[name]
            old_rows = FIRST_ID
        else:
            entry = MAPPING_TABLES[name]
            stride = entry["stride"]
            refs = dict.fromkeys(entry["refs"], 0)
            source = rom.pointer(entry["refs"][0])
            old_rows = FIRST_ID - 1
        if any(rom.pointer(at) != source + addend for at, addend in refs.items()):
            raise RomError(f"Next102 {name} reference set differs")
        data = bytearray(rom.read(source, old_rows * stride))
        overrides = rows.get(name, {})
        if name == "cry":
            # Native cry indices start with species 276; the old mapping
            # allocation includes certified padding after the live rows.
            used = (FIRST_ID - CRY_MAPPING_BIAS) * stride
            data[used:used] = bytes(len(donors) * stride)
        for ident, donor in enumerate(donors, FIRST_ID):
            value = overrides[ident] if ident in overrides else _row(rom, name, donor, ident, source, stride)
            if not isinstance(value, bytes) or len(value) != stride:
                raise RomError(f"Next103 {name} row {ident} has invalid size")
            if name == "cry":
                at = (ident - CRY_MAPPING_BIAS) * stride
                data[at:at + stride] = value
            else:
                data.extend(value)
        if name == "level_up":
            if source + old_rows * stride != LEARNSET_AUX_START:
                raise RomError("Next102 learnset checksum boundary differs")
            aux = rom.read(LEARNSET_AUX_START, LEARNSET_AUX_BYTES)
            if aux[-2:] != b"\xff\xff":
                raise RomError("Next102 learnset checksum sentinel differs")
            data.extend(aux)
        if len(data) != _length(name, total):
            raise RomError(f"Next103 {name} allocation extent differs")
        snapshots[name] = (data, refs)

    with rom.transaction("Extend native species tables for independent Mega forms"):
        for name, start in layout.items():
            data, refs = snapshots[name]
            rom.allocate(len(data), at=start)
            rom.write(start, data)
            for at, addend in refs.items():
                rom.write_pointer(at, start + addend)
        rom.write(SPECIES_COUNT_LITERALS[0], struct.pack("<I", total))
        for at in (*SPECIES_COUNT_LITERALS[1:], *species_native_limits.LIMITS):
            rom.write(at, struct.pack("<I", total - 1))
        if grown_layout(rom) != layout:
            raise RomError("Next103 species table readback differs from its plan")
        from .native_teaching_bounds import install_expanded
        install_expanded(project)
    project.adapter._sync_layout()
    return dict(layout)


def validate(project):
    """Reject partial relocations, missing allocations and invalid Mega dex aliases."""
    rom = project.rom
    try:
        layout = grown_layout(rom)
        if layout is None:
            return []
        total = _word(rom.data, SPECIES_COUNT_LITERALS[0])
        for name, start in layout.items():
            end = start + _length(name, total)
            if (start, end) not in rom.allocations:
                raise RomError(f"Next103 {name} does not have its complete table allocation")
            if name in MAPPING_TABLES:
                if any(rom.pointer(at) != start for at in MAPPING_TABLES[name]["refs"]):
                    raise RomError(f"Next103 {name} mapping readers disagree")
        for ident in range(FIRST_ID, total):
            at = layout["evolutions"] + ident * 40
            method, parameter, donor, _ = struct.unpack("<4H", rom.read(at, 8))
            if method != 0xFF or parameter != 0 or not 0 < donor < FIRST_ID:
                raise RomError(f"Next103 species {ident} has no native Mega reversion")
            for name in ("national", "regional"):
                at = layout[name]
                if rom.read(at + (ident - 1) * 2, 2) != rom.read(at + (donor - 1) * 2, 2):
                    raise RomError(f"Next103 species {ident} has an unrelated Pokédex mapping")
    except (RomError, ValueError, struct.error) as exc:
        return [{"severity": "error", "message": f"Next103 species extension: {exc}"}]
    return []
