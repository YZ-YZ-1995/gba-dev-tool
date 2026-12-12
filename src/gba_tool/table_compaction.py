"""Repack identified live tables inside already approved allocation pools.

No source bytes gain allocation permission here. SourceSpaceRecovery already
owns and retires the source tables; this module only rearranges their allocated
copies. Unknown allocations, including user artwork and code, stay fixed.
"""

import hashlib

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


def _holes(pools, occupied):
    result = []
    for start, end in pools:
        cursor = start
        for a, b in sorted(occupied):
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                result.append((cursor, a))
            cursor = max(cursor, b)
        if cursor < end:
            result.append((cursor, end))
    return result


def _pack(owners, holes):
    """Place larger tables first, backtracking only across distinct hole sizes."""
    failed, visited = set(), 0
    remaining = [sum(owner["end"] - owner["start"] for owner in owners[index:])
                 for index in range(len(owners) + 1)]

    def place(index, bins):
        nonlocal visited
        if index == len(owners):
            return []
        capacities = tuple(sorted(max(0, b - ((a + 3) & ~3)) for a, b in bins))
        state = index, capacities
        if state in failed or sum(capacities) < remaining[index]:
            return None
        # shortcut: bound combinatorial search; revisit for larger content sets.
        visited += 1
        if visited > 100000:
            return None
        owner = owners[index]
        size = owner["end"] - owner["start"]
        choices = sorted((b - ((a + 3) & ~3) - size, a, n)
                         for n, (a, b) in enumerate(bins) if ((a + 3) & ~3) + size <= b)
        seen = set()
        for spare, _, chosen in choices:
            if spare in seen:
                continue
            seen.add(spare)
            a, b = bins[chosen]
            target = (a + 3) & ~3
            next_bins = bins.copy()
            next_bins[chosen] = target + size, b
            tail = place(index + 1, next_bins)
            if tail is not None:
                return [(owner, target), *tail]
        failed.add(state)
        return None

    return place(0, holes)


class OwnedTableCompaction:
    def __init__(self, project):
        if project.rom.sha256 != VERIFIED_SHA256:
            raise RomError("Table compaction requires the exact verified UE55 source")
        self.project, self.rom = project, project.rom
        self._pending_references = set()

    def allocate(self, size, *, pending_references=()):
        """Retry only a table allocation that failed for lack of approved space."""
        try:
            return self.rom.allocate(size)
        except RomError as error:
            if not str(error).startswith("No approved free space fits;"):
                raise
        # The caller has snapshotted and released these tables. Their old pointer
        # values can now coincide with a different live allocation; never infer
        # ownership from those temporarily stale values.
        self._pending_references = set(pending_references)
        try:
            with self.rom.transaction("Allocate reviewed table with space recovery"):
                if not self.prepare(size)["possible"]:
                    recovery = getattr(self.project, "space_recovery", None)
                    species = self.project.species_addition
                    if (recovery is not None and recovery.active and not recovery.learnsets.active
                            and species is not None and species.active
                            and not self._pending_references.intersection(species.references["level_up"])):
                        recovery.learnsets.apply()
                self.compact(size)
                return self.rom.allocate(size)
        finally:
            self._pending_references = set()

    def _owners(self):
        """Only complete allocated tables with a reviewed external reference list."""
        from .capacity import MAPPING_TABLES, MAX_NEW_IDS
        from .species_addition import TABLES as SPECIES_TABLES
        from . import ability_addition as abilities, item_addition as items
        from .egg_expansion import POINTERS, NATIVE_READ_WORDS

        project, rom = self.project, self.rom
        owners = {}

        def add(label, base, stride, minimum, maximum, references):
            references = dict(references)
            if self._pending_references.intersection(references):
                return
            allocation = next(((a, b) for a, b in rom.allocations if a == base), None)
            if allocation is None:
                return
            size = allocation[1] - base
            if size % stride or not minimum <= size // stride <= maximum:
                raise RomError(f"Unverified allocated table extent: {label}")
            if not references or any(rom.pointer(at) != base + delta for at, delta in references.items()):
                raise RomError(f"Inconsistent native table references: {label}")
            if allocation in owners:
                raise RomError("Different table owners share one allocation")
            owners[allocation] = {"label": label, "start": base, "end": allocation[1],
                                  "references": references}

        manager = project.species_addition
        if manager is not None and manager.active:
            for key, (_, stride) in SPECIES_TABLES.items():
                base = manager.offset(key)
                constant = key == "frames" and manager._frames_folded() and (base, base + 4) in rom.allocations
                add("species." + key, base, stride, 1 if constant else 1201,
                    1 if constant else 1200 + MAX_NEW_IDS["species"], manager.references[key])
            for name, entry in MAPPING_TABLES.items():
                base = rom.pointer(entry["refs"][0])
                add("species.mapping." + name, base, entry["stride"], 1201,
                    1199 + MAX_NEW_IDS["species"], ((at, 0) for at in entry["refs"]))
        manager = project.move_addition
        if manager is not None and manager.active:
            for key, stride, minimum in (("stats", 12, 939), ("names", 13, 939),
                                          ("descriptions", 4, 938)):
                add("moves." + key, manager.offset(key), stride, minimum,
                    minimum - 1 + MAX_NEW_IDS["moves"], manager.references[key])
        manager = project.ability_addition
        if manager is not None and manager.active:
            for key, stride, refs in (("names", 13, abilities.NAME_REFERENCES),
                                      ("descriptions", 4, abilities.DESCRIPTION_REFERENCES)):
                add("abilities." + key, manager.layout[key], stride, 343,
                    342 + MAX_NEW_IDS["abilities"], ((at, 0) for at in refs))
        manager = project.item_addition
        if manager is not None and manager.active:
            add("items.records", manager.offset, items.ITEM_STRIDE, 801,
                800 + MAX_NEW_IDS["items"], manager.references)
            add("items.icons", rom.pointer(items.ICON_REFERENCES[0]), 8, 801,
                800 + MAX_NEW_IDS["items"], ((at, 0) for at in items.ICON_REFERENCES))
        manager = project.egg_expansion
        if manager is not None and manager.active:
            add("egg", manager.offset, 2, NATIVE_READ_WORDS, NATIVE_READ_WORDS,
                ((at, 0) for at in POINTERS))
        for owner in owners.values():
            for at in owner["references"]:
                if any(a <= at < b for a, b in owners):
                    raise RomError("Table compaction does not move embedded reference cells")
        return list(owners.values())

    def prepare(self, required_bytes):
        """Plan a contiguous hole while keeping all unidentified allocations fixed."""
        if type(required_bytes) is not int or required_bytes <= 0:
            raise RomError("Compaction requires a positive byte count")
        rom = self.rom
        owners = self._owners()
        movable = {(owner["start"], owner["end"]) for owner in owners}
        pools = sorted([(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges)
        # Native layout recovery distinguishes extensions by their table base.
        # Keep allocator starts away from the corresponding original addresses.
        identity_bases = (0xF186E0, 0x1D3022C, 0x1D2AD00, 0xFC2C7C, 0x1D780CC)
        guards = [(at, at + 4) for at in identity_bases
                  if any(a <= at and at + 4 <= b for a, b in pools)
                  and not any(a <= at < b and (a, b) not in movable for a, b in rom.allocations)]
        free = _holes(pools, rom.allocations)
        largest = max((b - ((a + 3) & ~3) for a, b in free), default=0)
        base = {"source_sha256": rom.sha256, "required_bytes": required_bytes,
                "largest_free_before": largest, "total_free_bytes": sum(b - a for a, b in free),
                "allocation_pools": pools, "fixed_allocations": [span for span in rom.allocations if span not in movable],
                "identity_guards": guards, "movable_tables": owners, "new_source_authorizations": 0}
        if largest >= required_bytes and not guards:
            return {**base, "possible": True, "moves": [], "reserved_hole": None}
        if sum(b - a for a, b in free) < required_bytes:
            return {**base, "possible": False, "moves": [], "reason": "Insufficient total approved free space"}
        holes = _holes(pools, base["fixed_allocations"] + guards)
        ordered = sorted(owners, key=lambda owner: (owner["start"] - owner["end"], owner["label"]))
        for index, (start, end) in enumerate(holes):
            for reserve in ((start + 3) & ~3, (end - required_bytes) & ~3):
                if not start <= reserve or reserve + required_bytes > end:
                    continue
                bins = holes[:index] + holes[index + 1:]
                bins += [(start, reserve), (reserve + required_bytes, end)]
                placements = _pack(ordered, bins)
                if placements is not None:
                    moves = [{**owner, "target": target,
                              "sha256": hashlib.sha256(rom.read(owner["start"], owner["end"] - owner["start"])).hexdigest()}
                             for owner, target in placements]
                    return {**base, "possible": True, "moves": moves,
                            "reserved_hole": [reserve, reserve + required_bytes]}
        return {**base, "possible": False, "moves": [],
                "reason": "Identified tables do not fit around the required contiguous hole"}

    def compact(self, required_bytes):
        """Copy live bytes and update only reviewed references in one transaction.

        A growth caller may have released its old allocation after taking a RAM
        snapshot. Its enclosing transaction must finish and validate that growth.
        """
        plan = self.prepare(required_bytes)
        if not plan["possible"]:
            raise RomError("Verified table compaction cannot satisfy allocation: " + plan["reason"])
        if not plan["moves"] and not plan["identity_guards"]:
            return plan
        moved = [move for move in plan["moves"] if move["start"] != move["target"]]
        if moved:
            from .learnset_recovery import _words_into
            references = {at: move["start"] + delta for move in moved
                          for at, delta in move["references"].items()}
            spans = [(move["start"], move["end"]) for move in moved]
            for at, target in _words_into(self.rom.data, spans):
                if references.get(at) != target:
                    raise RomError(f"Table compaction refused unclassified reference at 0x{at:X} to 0x{target:X}")
        snapshots = [self.rom.read(move["start"], move["end"] - move["start"]) for move in plan["moves"]]
        with self.rom.transaction("Compact reviewed allocated tables"):
            for move in plan["moves"]:
                self.rom.release(move["start"], move["end"])
            for start, end in plan["identity_guards"]:
                self.rom.allocate(end - start, at=start)
            for move, payload in zip(plan["moves"], snapshots):
                target = self.rom.allocate(len(payload), at=move["target"])
                self.rom.write(target, payload)
            for move in plan["moves"]:
                for at, delta in move["references"].items():
                    self.rom.write_pointer(at, move["target"] + delta)
            for move, payload in zip(plan["moves"], snapshots):
                if self.rom.read(move["target"], len(payload)) != payload:
                    raise RomError("Compaction changed live table bytes")
                if any(self.rom.pointer(at) != move["target"] + delta for at, delta in move["references"].items()):
                    raise RomError("Compaction lost a native table reference")
            free = _holes(sorted([(a, b) for a, b, _ in self.rom.free_ranges] + self.rom.recycled_ranges),
                          self.rom.allocations)
            if not any(((a + 3) & ~3) + required_bytes <= b for a, b in free):
                raise RomError("Compaction did not produce the planned contiguous space")
        return plan
