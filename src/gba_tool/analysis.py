"""Read-only evidence for table expansion; byte matches never authorize writes."""

from bisect import bisect_right
import hashlib
import re
import struct

from . import resource_manager
from .rom import GBA_BASE, MAX_ROM_SIZE, RomError


def _pointer_words(data):
    # Scan every byte alignment, including a pointer ending at the final ROM byte.
    for match in re.finditer(b"[\x08\x09]", data):
        at = match.start() - 3
        if at >= 0:
            value = struct.unpack_from("<I", data, at)[0]
            if GBA_BASE <= value < GBA_BASE + len(data):
                yield at, value - GBA_BASE


def _location(rom, at, size=4):
    labels = [label for start, end, label in rom.regions if start <= at and at + size <= end]
    if labels:
        return {"location_kind": "registered_data", "region_labels": labels}
    if any(start <= at and at + size <= end for start, end in rom.allocations):
        return {"location_kind": "allocation", "region_labels": []}
    return {"location_kind": "unclassified", "region_labels": []}


def audit_pointer_targets(rom, offsets):
    """Read selected four-byte locations without asserting they are pointer fields."""
    if not isinstance(offsets, (list, tuple)):
        raise RomError("Pointer offsets must be a list or tuple")
    data = rom.data
    result = []
    for at in offsets:
        if type(at) is not int or not 0 <= at <= len(data) - 4:
            raise RomError("Pointer location must contain four bytes inside the ROM")
        value = struct.unpack_from("<I", data, at)[0]
        target = value - GBA_BASE
        if value == 0:
            status = "null"
        elif 0 <= target < len(data):
            status = "rom"
        elif GBA_BASE <= value < GBA_BASE + MAX_ROM_SIZE:
            status = "outside_rom"
        else:
            status = "not_rom_pointer"
        result.append({"offset": at, "value": value, "source_value": struct.unpack_from("<I", rom.source, at)[0],
                       "status": status, "target": target if status == "rom" else None,
                       "word_aligned": at % 4 == 0, **_location(rom, at),
                       "target_region_labels": [label for start, end, label in rom.regions
                                                if status == "rom" and start <= target < end]})
    return result


def _intersect(first, second):
    result, left, right = [], 0, 0
    while left < len(first) and right < len(second):
        a, b = first[left]
        c, d = second[right]
        if max(a, c) < min(b, d):
            result.append((max(a, c), min(b, d)))
        if b <= d:
            left += 1
        else:
            right += 1
    return result


def free_space_candidates(rom, min_size=256, *, excluded_ranges=()):
    """Find unapproved FF runs; pointer matches and absence of matches prove no ownership."""
    if type(min_size) is not int or min_size <= 0:
        raise RomError("Minimum candidate size must be a positive integer")
    data = rom.data
    if min_size > len(data):
        return []
    if not isinstance(excluded_ranges, (list, tuple)) or any(not isinstance(row, (list, tuple)) or len(row) != 2 for row in excluded_ranges):
        raise RomError("Excluded ranges must be a list or tuple of start/end pairs")
    protected = ([(0, 0xC0)] + [(a, b) for a, b, _ in rom.regions + rom.free_ranges]
                 + list(rom.allocations) + [(a, b) for a, b in excluded_ranges])
    for start, end in protected:
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(data):
            raise RomError("Invalid registered ROM range; candidate scan aborted")
    protected.sort()
    pattern = re.compile(b"\xff{%d,}" % min_size)
    source_runs = [(match.start(), match.end()) for match in pattern.finditer(rom.source)]
    current_runs = source_runs if data == rom.source else [(match.start(), match.end()) for match in pattern.finditer(data)]
    result, blocked = [], 0
    for start, end in _intersect(source_runs, current_runs):
        while blocked < len(protected) and protected[blocked][1] <= start:
            blocked += 1
        index, cursor = blocked, start
        while index < len(protected) and protected[index][0] < end:
            a, b = protected[index]
            if a - cursor >= min_size:
                result.append({"start": cursor, "end": a, "size": a - cursor, "fill": 255,
                               "pointer_hits": 0, "approved": False})
            cursor = max(cursor, b)
            index += 1
        if end - cursor >= min_size:
            result.append({"start": cursor, "end": end, "size": end - cursor, "fill": 255,
                           "pointer_hits": 0, "approved": False})
    if result:
        starts = [row["start"] for row in result]
        for _, target in _pointer_words(data):
            index = bisect_right(starts, target) - 1
            if index >= 0 and target < result[index]["end"]:
                result[index]["pointer_hits"] += 1
    return result


def analyze_expansion(rom, adapter):
    """Report adapter tables and exact incoming byte matches, without changing permissions."""
    if getattr(adapter, "rom", None) is not rom:
        raise RomError("Analysis adapter must belong to this ROM")
    data = rom.data
    tables = []
    for name, table in adapter.tables.items():
        start, count, stride = table["offset"], table["count"], table["stride"]
        if (type(start) is not int or type(count) is not int or type(stride) is not int
                or not 0 <= start < len(data) or count <= 0 or stride < 0):
            raise RomError(f"Invalid adapter table extent: {name}")
        end = start + count * stride if stride else next((b for a, b, _ in rom.regions if a == start), None)
        if end is not None and not start < end <= len(data):
            raise RomError(f"Invalid adapter table extent: {name}")
        tables.append({"name": name, "kind": "game_data", "start": start, "end": end,
                       "count": count, "stride": stride,
                       "extent_basis": "count_times_stride" if stride else "registered_region" if end else "unknown"})
    ue55 = getattr(adapter, "id", None) == "ultimate-emerald-55" and rom.sha256 == resource_manager.VERIFIED_SHA256
    if ue55:
        for name, table in resource_manager.TABLES.items():
            tables.append({"name": name, "kind": "resource_table", "start": table["offset"],
                           "end": table["offset"] + resource_manager.SPECIES_COUNT * table["stride"],
                           "count": resource_manager.SPECIES_COUNT, "stride": table["stride"],
                           "extent_basis": "fingerprinted_resource_definition"})
        for a, b, label in rom.regions:
            if label in ("UE55 species names", "UE55 species abilities", "UE55 move names", "UE55 move description pointers", "UE55 Eevee evolution override") or label.startswith("UE55 cry"):
                tables.append({"name": label, "kind": "registered_support_data", "start": a,
                               "end": b, "count": None, "stride": None, "extent_basis": "registered_region"})
    targets = {table["start"] for table in tables}

    def references(blob):
        found = {target: [] for target in targets}
        for at, target in _pointer_words(blob):
            if target in found:
                found[target].append(at)
        return found

    current = references(data)
    source = current if data == rom.source else references(rom.source)
    for table in tables:
        locations = current[table["start"]]
        table["pointer_value"] = GBA_BASE + table["start"]
        table["reference_count"] = len(locations)
        table["source_reference_offsets"] = source[table["start"]]
        table["references"] = [{"offset": at, "word_aligned": at % 4 == 0,
                                "halfword_aligned": at % 2 == 0, **_location(rom, at)} for at in locations]
    return {"adapter_id": getattr(adapter, "id", None), "rom_size": len(data), "source_sha256": rom.sha256,
            "working_sha256": hashlib.sha256(data).hexdigest(), "fingerprinted_ue55": ue55,
            "counts": {"species": adapter.species_count, "moves": adapter.move_count}, "tables": tables,
            "scan": {"alignments": "all", "encoding": "little_endian_u32_gba_rom_address",
                     "evidence": "exact_byte_matches_only", "code_references_verified": False},
            "expansion_ready": False,
            "limitations": ["Byte matches may be data coincidences; computed addresses and interior references are not found.",
                            "A complete relocation/expansion profile still needs all engine count checks, parallel tables, animations and gameplay references.",
                            "Table extents and FF candidates never authorize relocation, new IDs or engine patches."]}
