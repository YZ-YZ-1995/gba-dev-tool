"""Jointly pack pinned artwork and closed, allocated learning/table owners.

Unknown literal references keep their complete payload allocation fixed.  The
only embedded pointer cells this module moves are the typed level-up slots in
the complete, independently reviewed species.level_up table.
"""

from bisect import bisect_right
import hashlib
import json
from unittest.mock import patch

from . import gen9_assets
from .learnset_recovery import BANK, _words_into
from .resources import ResourceError, _decode_lz77, lz77_compress
from .rom import RomError
from .table_compaction import OwnedTableCompaction, _holes, _pack


IDENTITY_BASES = (0xF186E0, 0x1D3022C, 0x1D2AD00, 0xFC2C7C, 0x1D780CC)
LITERAL_AUDIT = gen9_assets.ROOT / "artifacts/ue56-level-owner-literal-audit.json"
LITERAL_AUDIT_SHA256 = "e0ac323f48a6c7899d9c4ce130c5752d9ec58412fbffd6ccc4de0ae506ecb3c4"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _merged(spans):
    result = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1] = result[-1][0], max(end, result[-1][1])
        else:
            result.append((start, end))
    return result


def _pack_typed(owners, holes, forbidden):
    """Conservative bounded packing that respects validator-retired domains."""
    if not any(forbidden.values()):
        return _pack(owners, holes)
    failed, visited = set(), 0

    def place(index, bins):
        nonlocal visited
        if index == len(owners):
            return []
        # Addresses affect admissibility; equal capacities are not equivalent.
        state = index, tuple(sorted(bins))
        if state in failed:
            return None
        visited += 1
        if visited > 100000:
            return None
        owner = owners[index]
        size = owner["end"] - owner["start"]
        kind = "level" if owner["label"].startswith("level.") else "art" if owner["label"].startswith("art.") else "table"
        choices = []
        for n, (start, end) in enumerate(bins):
            target = (start + 3) & ~3
            for low, high in sorted(forbidden.get(kind, [])):
                if target < high and low < target + size:
                    target = (high + 3) & ~3
            if target + size <= end:
                choices.append((end - start - size, target, n))
        for _, target, chosen in sorted(choices):
            start, end = bins[chosen]
            next_bins = bins[:chosen] + bins[chosen + 1:]
            if start < target:
                next_bins.append((start, target))
            if target + size < end:
                next_bins.append((target + size, end))
            tail = place(index + 1, next_bins)
            if tail is not None:
                return [(owner, target), *tail]
        failed.add(state)
        return None

    return place(0, list(holes))


def _level_bytes(project):
    adapter, rom = project.adapter, project.rom
    table = adapter.species_offset("level_up")
    result = {}
    for species in range(adapter.species_count):
        pointer = rom.read(table + species * 4, 4)
        if pointer == bytes(4):
            result[species] = None
            continue
        start = rom.pointer(table + species * 4)
        _, end = adapter._read_levels(start)
        result[species] = rom.read(start, end - start)
    return result


def _reviewed_non_pointer_literals(project):
    """Accept only nine fixed, unchanged native PCM/sprite data words."""
    data = LITERAL_AUDIT.read_bytes()
    if _sha(data) != LITERAL_AUDIT_SHA256:
        raise RomError("Reviewed literal classification audit SHA-256 differs")
    audit = json.loads(data)
    rom = project.rom
    if audit["source_sha256"] != rom.sha256:
        raise RomError("Reviewed literal classification requires the exact audited source")
    accepted = {}
    for row in audit["records"]:
        if not row["allowed_to_ignore_as_pointer"]:
            continue
        at, owner = row["raw_offset"], row["owner"]
        value = bytes.fromhex(row["raw_word_4_hex"])
        block = owner["block"]
        start, end = block["start"], block["end_exclusive"]
        source, current = rom.source[start:end], rom.read(start, end - start)
        if (rom.source[at:at + 4] != value or rom.read(at, 4) != value
                or source != current or _sha(source) != block["source_sha256"]):
            raise RomError("Reviewed non-pointer data block changed")
        if row["classification"] == "confirmed_pcm_sample_bytes":
            header = bytes.fromhex(owner["header16_hex"])
            flags = int.from_bytes(header[:4], "little")
            loop_start, loop_end = int.from_bytes(header[8:12], "little"), int.from_bytes(header[12:16], "little")
            if (current[:16] != header or flags & 1 or not 0 <= loop_start <= loop_end
                    or end != start + 16 + loop_end or not start + 16 <= at < at + 4 <= end
                    or not owner["tone_references"]):
                raise RomError("Reviewed uncompressed PCM ownership evidence differs")
            for tone in owner["tone_references"]:
                cell, record = tone["record_start"], bytes.fromhex(tone["record12_hex"])
                if (rom.source[cell:cell + 12] != record or rom.read(cell, 12) != record
                        or record[0] & 7 or int.from_bytes(record[4:8], "little") != 0x8000000 + start):
                    raise RomError("Reviewed PCM tone reference changed")
        elif row["classification"] == "confirmed_registered_lz77_sprite_bytes":
            species, kind = owner["source_species_id"], owner["kind"]
            native = project.resources._asset(species, kind, source=True)
            live = project.resources._asset(species, kind)
            if (native["offset"] != start or live["offset"] != start or native["size"] != end - start
                    or native["data"] != current or live["data"] != current
                    or _sha(live["decoded"]) != owner["decoded_sha256"]
                    or not start <= at < at + 4 <= end):
                raise RomError("Reviewed registered sprite ownership evidence differs")
        else:
            raise RomError("Unreviewed non-pointer classification")
        accepted[at] = row["decoded_target"]
    if len(accepted) != 9:
        raise RomError("Reviewed literal classifications must contain exactly nine words")
    return accepted


class OwnedAssetLayout:
    def __init__(self, project):
        self.project, self.rom = project, project.rom

    def _closed_tables(self, tables):
        """A registered reference list alone never proves complete ownership."""
        spans = sorted((row["start"], row["end"]) for row in tables)
        starts = [start for start, end in spans]
        expected = {at: row["start"] + delta for row in tables
                    for at, delta in row["references"].items()}
        unknown, blocked = [], set()
        for at, target in _words_into(self.rom.data, spans):
            if expected.get(at) != target:
                start = starts[bisect_right(starts, target) - 1]
                blocked.add(start)
                unknown.append({"at": at, "target": target, "owner_start": start})
        return ([row for row in tables if row["start"] not in blocked],
                [row for row in tables if row["start"] in blocked], unknown)

    def _level_owners(self, species, tables, reviewed_literals=False):
        project, rom = self.project, self.rom
        adapter = project.adapter
        level_table = next((row for row in tables if row["label"] == "species.level_up"), None)
        if level_table is None:
            raise RomError("Joint artwork packing requires an allocated level pointer table")
        if (not isinstance(species, (list, tuple, set)) or not species
                or any(type(value) is not int or not 1200 <= value < adapter.species_count for value in species)
                or len(set(species)) != len(species)):
            raise RomError("Movable learning species require explicit, distinct actual new IDs")
        candidates, fixed = {}, []
        allocated = dict(rom.allocations)
        for ident in species:
            start = rom.pointer(level_table["start"] + ident * 4)
            _, end = adapter._read_levels(start)
            if allocated.get(start) != end:
                fixed.append({"species": ident, "start": start, "end": end,
                              "reason": "Not one complete independently allocated level list"})
                continue
            candidates.setdefault(start, {"label": f"level.{ident}", "start": start,
                                           "end": end, "references": {}})
        spans = sorted((row["start"], row["end"]) for row in candidates.values())
        starts = [start for start, end in spans]
        expected, invalid = {}, set()
        for ident in range(adapter.species_count):
            at = level_table["start"] + ident * 4
            if rom.read(at, 4) == bytes(4):
                continue
            target = rom.pointer(at)
            index = bisect_right(starts, target) - 1
            if index < 0 or target >= spans[index][1]:
                continue
            start, end = spans[index]
            # Known shared suffixes must retain a complete native entry boundary.
            _, suffix_end = adapter._read_levels(target)
            if (target - start) % 3 or suffix_end != end:
                invalid.add(start)
                continue
            candidates[start]["references"][at] = target - start
            expected[at] = target
        ignored = _reviewed_non_pointer_literals(project) if reviewed_literals else {}
        unknown, classified = [], []
        for at, target in _words_into(rom.data, spans):
            if expected.get(at) != target:
                if ignored.get(at) == target:
                    classified.append({"at": at, "target": target})
                    continue
                index = bisect_right(starts, target) - 1
                invalid.add(starts[index])
                unknown.append({"at": at, "target": target, "owner_start": starts[index]})
        movable = []
        for start, row in candidates.items():
            if start in invalid or not row["references"]:
                fixed.append({**row, "reason": "Unclassified literal reference or invalid shared entry boundary"})
            else:
                row["sha256"] = _sha(rom.read(start, row["end"] - start))
                movable.append(row)
        return movable, fixed, unknown, classified

    def prepare(self, species_map, *, level_species, extra_duplicates=False, reviewed_literals=False):
        """Plan all assets together; allocate or authorize no bytes."""
        prepared, source_plan = gen9_assets._prepare(
            self.project, species_map, gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
        if source_plan["refused"]:
            raise ResourceError("Pinned artwork source preflight refused: " + repr(source_plan["refused"]))
        requests = []
        for row in prepared:
            if row["icon_palette_index"] not in (0, 1, 2):
                raise ResourceError("Joint layout currently requires an unchanged native icon palette 0/1/2")
            for kind, decoded in row["assets"].items():
                current = self.project.resources._asset(row["target_id"], kind)
                if current["decoded"] == decoded:
                    continue
                if self.project.resources._references(current["offset"]) <= 1:
                    raise ResourceError("Joint layout refuses a target with a unique editable existing asset")
                encoded = decoded if kind == "icon" else lz77_compress(decoded)
                if kind != "icon":
                    encoded = encoded[:_decode_lz77(encoded, 0x10000)[1]]
                requests.append({"label": f"art.{row['target_id']}.{kind}", "start": 0,
                                 "end": len(encoded), "species": row["target_id"], "kind": kind,
                                 "sha256": _sha(encoded), "decoded_sha256": _sha(decoded)})
        all_tables = OwnedTableCompaction(self.project)._owners()
        tables, fixed_tables, table_unknown = self._closed_tables(all_tables)
        for row in tables:
            row["sha256"] = _sha(self.rom.read(row["start"], row["end"] - row["start"]))
        levels, fixed_levels, unknown, classified = self._level_owners(level_species, all_tables, reviewed_literals)
        # The typed level cells may remain in a fixed table, or move with its
        # complete reviewed owner. No other embedded reference kind is accepted.
        for row in levels:
            for at in row["references"]:
                if any(parent["start"] <= at < parent["end"] and parent["label"] != "species.level_up"
                       for parent in all_tables):
                    raise RomError("Unreviewed level pointer parent")
        owners = tables + levels
        movable = {(row["start"], row["end"]) for row in owners}
        fixed = [span for span in self.rom.allocations if span not in movable]
        extra = []
        if extra_duplicates:
            audit = self.project.space_recovery.extra_duplicates.prepare()
            extra = list(map(tuple, audit["owners"]))
        pools = _merged([(a, b) for a, b, _ in self.rom.free_ranges]
                        + self.rom.recycled_ranges + extra)
        guards = [(at, at + 4) for at in IDENTITY_BASES
                  if any(a <= at and at + 4 <= b for a, b in pools)
                  and not any(a <= at < b for a, b in fixed)]
        recovery = self.project.space_recovery
        forbidden = {"level": [BANK] if recovery.learnsets.active else [], "art": []}
        if recovery.extra_duplicates.active or extra_duplicates:
            forbidden["art"] = list(map(tuple, recovery.extra_duplicates.prepare()["owners"]))
        placements = _pack_typed(sorted(owners + requests, key=lambda row: (row["start"] - row["end"], row["label"])),
                                 _holes(pools, fixed + guards), forbidden)
        return {"format": "ue56-owned-art-layout-1", "input_working_sha256": _sha(self.rom.data),
                "source_commit": gen9_assets.COMMIT, "source_plan": source_plan,
                "species_map": dict(species_map), "level_species": list(level_species),
                "possible": placements is not None, "extra_duplicates": extra_duplicates,
                "extra_source_owners": extra, "new_source_authorizations": 0,
                "free_bytes_before": sum(b - a for a, b in _holes(pools, self.rom.allocations)),
                "asset_bytes": sum(row["end"] for row in requests), "asset_requests": requests,
                "fixed_level_owners": fixed_levels, "unclassified_literals_kept_fixed": unknown,
                "fixed_table_owners": fixed_tables, "unclassified_table_literals_kept_fixed": table_unknown,
                "reviewed_non_pointer_literals": classified, "literal_audit_sha256": LITERAL_AUDIT_SHA256 if reviewed_literals else None,
                "identity_guards": guards,
                "typed_forbidden_ranges": forbidden,
                "placements": [] if placements is None else [{**row, "target": target} for row, target in placements]}

    def apply(self, species_map, *, level_species, extra_duplicates=False, reviewed_literals=False):
        """Move closed owners and import every planned asset in one transaction."""
        plan = self.prepare(species_map, level_species=level_species, extra_duplicates=extra_duplicates,
                            reviewed_literals=reviewed_literals)
        if not plan["possible"]:
            raise RomError("Closed allocated owners do not fit all requested pinned artwork")
        rom = self.rom
        before_levels = _level_bytes(self.project)
        with rom.transaction("Jointly pack owned tables, learning and pinned artwork"):
            if extra_duplicates:
                self.project.space_recovery.extra_duplicates.apply()
                plan = self.prepare(species_map, level_species=level_species, reviewed_literals=reviewed_literals)
                if not plan["possible"]:
                    raise RomError("Post-recovery artwork layout no longer fits")
                plan["extra_duplicates_applied"] = True
            moves = [row for row in plan["placements"] if not row["label"].startswith("art.")]
            snapshots = {row["label"]: rom.read(row["start"], row["end"] - row["start"]) for row in moves}
            for row in moves:
                if _sha(snapshots[row["label"]]) != row["sha256"]:
                    raise RomError("Owner changed since joint packing preflight")
            for row in moves:
                rom.release(row["start"], row["end"])
            for start, end in plan["identity_guards"]:
                rom.allocate(end - start, at=start)
            for row in moves:
                payload = snapshots[row["label"]]
                rom.allocate(len(payload), at=row["target"])
                rom.write(row["target"], payload)
            expected_payloads = {label: bytearray(data) for label, data in snapshots.items()}
            relocated_cells = {}
            for row in moves:
                for at, delta in row["references"].items():
                    parents = [parent for parent in moves if parent["start"] <= at < parent["end"]]
                    if parents:
                        if (len(parents) != 1 or parents[0]["label"] != "species.level_up"
                                or not row["label"].startswith("level.") or (at - parents[0]["start"]) % 4):
                            raise RomError("Unreviewed embedded reference cell")
                        parent = parents[0]
                        offset = at - parent["start"]
                        cell = parent["target"] + offset
                        value = row["target"] + delta
                        expected_payloads[parent["label"]][offset:offset + 4] = (0x8000000 + value).to_bytes(4, "little")
                    else:
                        cell, value = at, row["target"] + delta
                    if cell in relocated_cells and relocated_cells[cell] != value:
                        raise RomError("Conflicting relocated reference cells")
                    relocated_cells[cell] = value
                    rom.write_pointer(cell, value)
            for row in moves:
                if rom.read(row["target"], row["end"] - row["start"]) != expected_payloads[row["label"]]:
                    raise RomError("Joint packing changed owner bytes beyond typed pointer cells")
            if any(rom.pointer(at) != value for at, value in relocated_cells.items()):
                raise RomError("Joint packing lost a reviewed native pointer")
            requests = {row["label"]: row for row in plan["placements"] if row["label"].startswith("art.")}
            allocated_requests = set()
            original_allocate = rom.allocate
            current_request = None
            original_replace = self.project.resources._replace

            def allocate_art(size, *, alignment=4, at=None):
                row = requests.get(current_request)
                if (row is None or current_request in allocated_requests or at is not None
                        or size != row["end"] or alignment != 4):
                    raise RomError("Artwork allocation differs from the complete joint layout")
                allocated_requests.add(current_request)
                return original_allocate(size, alignment=alignment, at=row["target"])

            def replace(species, kind, decoded, encoded=None):
                nonlocal current_request
                current_request = f"art.{species}.{kind}"
                try:
                    return original_replace(species, kind, decoded, encoded)
                finally:
                    current_request = None

            with patch.object(rom, "allocate", allocate_art), patch.object(self.project.resources, "_replace", replace):
                art_result = gen9_assets.import_assets(self.project, species_map)
            if allocated_requests != set(requests):
                raise RomError("The complete planned artwork batch was not allocated")
            if _level_bytes(self.project) != before_levels:
                raise RomError("Joint artwork packing changed a live level-learning payload")
            errors = [row for row in self.project.validate() if row["severity"] == "error"]
            if errors:
                raise RomError("Joint artwork packing validation failed: " + errors[0]["message"])
        return {**plan, "applied": True, "art_result": art_result,
                "all_level_payloads_preserved": True, "validate_errors": []}
