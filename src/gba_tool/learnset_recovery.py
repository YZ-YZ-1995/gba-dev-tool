"""Move a reviewed learnset bank into strictly owned duplicate image slots.

Every list is copied verbatim. No byte pattern grants free-space permission.
The source fingerprint and complete literal audit are recorded in
artifacts/ue56-level-bank-audit.json and ue56-dedup-space-audit.json.
"""

from bisect import bisect_right
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


BANK = (0x1D7E95E, 0x1D7FFEA)
DUPLICATES = (
    ("back_sprite", 879, 0xBFC570), ("back_sprite", 880, 0xBFC570),
    ("back_sprite", 891, 0x1627A98),
    *(("back_sprite", species, 0xBE10BC) for species in
      (1055, 1056, 1040, 1048, 1041, 1046, 1050, 1053, 1042, 1044)),
    ("normal_palette", 960, 0x14DB630),
    ("shiny_palette", 827, 0x14DF050), ("shiny_palette", 960, 0x14DB680),
)
# Both apparent 09D7xxxx addresses cross a selector/function-pointer boundary.
# Actual aligned callback words are 0809D7ED and 0809D7F9. Native 09D878
# references the 8-byte {selector, Thumb callback} table at 5102E0.
FALSE_MATCHES = (0x510303, 0x51030B)
EVIDENCE = {
    0x510300: "05000000edd7090806000000f9d70908",
    0x9D878: "e0025108",
    0x9D7EC: "00b5052011f0fefa01bc004700b5062011f0f8fa01bc0047",
}
_SOURCE_PLAN = None


def _words_into(data, spans):
    """All aligned and unaligned GBA-address words into the exact owners."""
    spans = sorted(spans)
    starts = [a for a, b in spans]
    if not isinstance(data, (bytes, bytearray)):
        data = bytes(data)
    prefixes = set()
    for start, end in spans:
        start, end = max(0, start), min(len(data), end)
        if start < end:
            prefixes.update(range((GBA_BASE + start) >> 16, ((GBA_BASE + end - 1) >> 16) + 1))
    matches = []
    # Search the address's upper halfword in C before checking the exact owner.
    for prefix in prefixes:
        needle = prefix.to_bytes(2, "little")
        at = data.find(needle, 2)
        while at >= 0:
            site = at - 2
            target = int.from_bytes(data[site:site + 4], "little") - GBA_BASE
            owner = bisect_right(starts, target) - 1
            if (site + 4 <= len(data) and 0 <= target < len(data)
                    and owner >= 0 and target < spans[owner][1]):
                matches.append((site, target))
            at = data.find(needle, at + 1)
    yield from sorted(matches, key=lambda match: (match[0] % 4, match[0]))


class LearnsetRecovery:
    def __init__(self, rom, adapter, resources):
        if rom.sha256 != VERIFIED_SHA256:
            raise RomError("Learnset recovery requires the exact verified source")
        self.rom, self.adapter, self.resources = rom, adapter, resources
        self._plan = None

    def prepare(self):
        global _SOURCE_PLAN
        if self._plan is not None:
            return self._plan
        if _SOURCE_PLAN is not None:
            self._plan = _SOURCE_PLAN
            return self._plan
        source = self.rom.source
        for at, expected in EVIDENCE.items():
            value = bytes.fromhex(expected)
            if source[at:at + len(value)] != value:
                raise RomError(f"Learnset literal classification evidence differs at {at:X}")
        payloads = sorted(set((a, b) for a, b in self.adapter._level_source.values()
                              if BANK[0] <= a < BANK[1]))
        cursor = BANK[0]
        for start, end in payloads:
            if start != cursor or not start < end <= BANK[1]:
                raise RomError("Learnset bank is not independently owned complete lists")
            cursor = end
        if cursor != BANK[1]:
            raise RomError("Learnset bank end differs from the reviewed list boundary")
        if any(a < BANK[1] and BANK[0] < b and not BANK[0] <= a < b <= BANK[1]
               for a, b in self.adapter._level_source.values()):
            raise RomError("Learnset bank crosses another source list or shared suffix")
        expected_refs = {0x1D89518 + species * 4: start
                         for species, (start, end) in self.adapter._level_source.items()
                         if BANK[0] <= start < BANK[1]}
        duplicates = []
        intervals = self.resources._source_intervals()
        if any(start < BANK[1] and BANK[0] < end for start, end in intervals):
            raise RomError("Learnset bank overlaps a source image owner")
        for kind, species, donor in DUPLICATES:
            asset = self.resources._asset(species, kind, source=True)
            start, end = asset["offset"], asset["offset"] + asset["size"]
            if asset["data"] != source[donor:donor + asset["size"]]:
                raise RomError("Learnset recovery duplicate image differs")
            if (start, end) not in intervals or any(a < end and start < b and (a, b) != (start, end) for a, b in intervals):
                raise RomError("Learnset recovery image has overlapping ownership")
            expected_refs[asset["pointer_offset"]] = start
            duplicates.append({"kind": kind, "species": species, "start": start,
                               "end": end, "donor": donor})
        owners = [BANK] + [(entry["start"], entry["end"]) for entry in duplicates]
        references = dict(_words_into(source, owners))
        for at in FALSE_MATCHES:
            if at not in references:
                raise RomError("Learnset false-match audit differs")
            references.pop(at)
        if references != expected_refs:
            raise RomError("Learnset/image source has unreviewed base or interior references")
        self._plan = {"payloads": payloads, "duplicates": duplicates, "owners": owners,
                      "source_references": expected_refs, "newly_owned_bytes": sum(b - a for a, b in owners)}
        _SOURCE_PLAN = self._plan
        return self._plan

    @property
    def active(self):
        return any(a <= BANK[0] and BANK[1] <= b for a, b in self.rom.recycled_ranges)

    def level_cells(self):
        base = self.adapter.species_offset("level_up")
        count = 1200
        allocation = next(((a, b) for a, b in self.rom.allocations if a == base), None)
        if allocation is not None:
            count = (allocation[1] - base) // 4
        return [base + species * 4 for species in range(count)]

    def _live_references(self):
        plan = self.prepare()
        references = {}
        for at in self.level_cells():
            value = struct.unpack("<I", self.rom.read(at, 4))[0]
            if value and BANK[0] <= value - GBA_BASE < BANK[1]:
                references[at] = value - GBA_BASE
        for entry in plan["duplicates"]:
            at = self.resources._pointer_at(entry["species"], entry["kind"])
            if self.rom.pointer(at) != entry["start"]:
                raise RomError("Duplicate image has been repointed; refusing source recovery")
            references[at] = entry["start"]
        return references

    def apply(self):
        """Retire only these complete owners, with rollback and byte comparisons."""
        if self.active:
            raise RomError("Reviewed learnset bank has already been recovered")
        from .table_compaction import _pack
        plan, rom = self.prepare(), self.rom
        refs = self._live_references()
        # A user-created alias is preserved only when it is a known level-table
        # cell. All other new pointer words, including resource aliases, refuse.
        for at, target in _words_into(rom.data, plan["owners"]):
            if refs.get(at) == target:
                continue
            if at in FALSE_MATCHES and rom.read(at, 4) == rom.source[at:at + 4]:
                continue
            dead = any(a <= at and at + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < at + 4 and at < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f"Learnset recovery would lose an unreviewed live reference at {at:X}")
        snapshots = {start: rom.read(start, end - start) for start, end in plan["payloads"]}
        for at, target in refs.items():
            if BANK[0] <= target < BANK[1]:
                owner = next(((a, b) for a, b in plan["payloads"] if a <= target < b), None)
                if owner is None or (target - owner[0]) % 3 or self.adapter._read_levels(target)[1] > owner[1]:
                    raise RomError("Edited learnset crosses its reviewed independent owner")
        holes = [(entry["start"], entry["end"]) for entry in plan["duplicates"]]
        tables = [{"label": str(start), "start": start, "end": end} for start, end in plan["payloads"]]
        placements = _pack(sorted(tables, key=lambda entry: entry["start"] - entry["end"]), holes)
        if placements is None:
            raise RomError("Reviewed duplicate slots cannot hold all complete learnsets")
        # Verify the complete live list catalog, including edited and suffix-shared rows.
        before = {at: self.adapter._read_levels(rom.pointer(at))[0] for at in self.level_cells()
                  if rom.read(at, 4) != bytes(4)}
        for entry in plan["duplicates"]:
            start, end, donor = entry["start"], entry["end"], entry["donor"]
            if rom.read(start, end - start) != rom.source[start:end] or rom.read(donor, end - start) != rom.source[donor:donor + end - start]:
                raise RomError("Duplicate image or its donor was edited; refusing to overwrite it")
        with rom.transaction("Recover reviewed learnset bank"):
            for entry in plan["duplicates"]:
                at = self.resources._pointer_at(entry["species"], entry["kind"])
                rom.write_pointer(at, entry["donor"])
                rom.recycle(entry["start"], entry["end"])
            moved = {}
            for owner, target in placements:
                payload = snapshots[owner["start"]]
                rom.allocate(len(payload), at=target)
                rom.write(target, payload)
                moved[owner["start"]] = target
                if rom.read(target, len(payload)) != payload:
                    raise RomError("Learnset recovery changed payload bytes")
            for at, target in refs.items():
                if BANK[0] <= target < BANK[1]:
                    start = next(a for a, b in plan["payloads"] if a <= target < b)
                    rom.write_pointer(at, moved[start] + target - start)
            rom.recycle(*BANK)
            after = {at: self.adapter._read_levels(rom.pointer(at))[0] for at in before}
            if before != after:
                raise RomError("Learnset recovery changed a live learning list")
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return plan

    def validate(self):
        if not self.active:
            return []
        plan = self.prepare()
        if any(start < BANK[1] and BANK[0] < end for start, end in self.resources._source_intervals()):
            return [{"severity": "error", "message": "Retired learnset bank overlaps a source image"}]
        for at in self.level_cells():
            value = struct.unpack("<I", self.rom.read(at, 4))[0]
            if value and BANK[0] <= value - GBA_BASE < BANK[1]:
                return [{"severity": "error", "message": "Live learnset still references its retired source bank"}]
        victims = [(entry["start"], entry["end"]) for entry in plan["duplicates"]]
        for kind in ("front_sprite", "back_sprite", "normal_palette", "shiny_palette", "icon"):
            for species in range(min(1200, self.adapter.species_count)):
                target = self.rom.pointer(self.resources._pointer_at(species, kind))
                if any(a <= target < b for a, b in victims):
                    return [{"severity": "error", "message": "Live image still references a retired duplicate"}]
        return []
