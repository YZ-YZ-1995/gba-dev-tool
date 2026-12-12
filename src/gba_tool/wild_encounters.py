"""Fingerprint-locked land encounter edits; reachability and capture are unverified."""

from collections import Counter
from functools import lru_cache
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .species_native_limits import LIMITS, MAX_NEW_SPECIES, SOURCE_COUNT
from .word_scan import word_sites


HEADERS, HEADER_COUNT, HEADER_STRIDE = 0xE17D50, 254, 20
KINDS = (("land", 12), ("water", 5), ("rock", 5), ("fishing", 10))
HEADER_REFERENCES = (0xB4D48, 0xB5438, 0xB54D8, 0xB5560, 0xB567C, 0xB56DC,
                     0xB5728, 0xB579C, 0xB57DC, 0xB5864, 0x13CC78, 0x13CCB4, 0x196C50)
EVIDENCE = (
    (0xB4CF8, "70b5002412480178051cff2932d0114ea000001980004319"),
    (0xB53AE, "2249aa0050198000043140180068141c"),
    (0x1D45506, "019a3b7852689b00d31858882100104b00f0"),
    (0x1D45558, "694e0b08"),
)
# Interior pointer-like source words have not yet been classified; keep replay
# authorization for older journals but exclude these payloads from new plans.
INTERIOR_REFERENCE_PAYLOADS = frozenset((
    0x9DA484, 0xA398F0, 0xA3EDDC, 0xA4A9A0, 0xA4B9F4, 0xB007A8,
    0xB007E0, 0xB008C4, 0xB00908, 0xB60018, 0xB60050,
))
PYRE_SECOND_FLOOR, PYRE_SHADOW_INFO = 0x551534, 0x1651564


def _inert_pyre_reference(source, payload, entry):
    if payload != PYRE_SECOND_FLOOR or entry != PYRE_SHADOW_INFO + 4:
        return False
    # This old copied record has no pointer consumers. Both live header
    # copies still resolve the same original (24,16) encounter info.
    return (source[PYRE_SHADOW_INFO-8:PYRE_SHADOW_INFO+24] == bytes.fromhex(
                '29297901242479010a0000003415550827275c00282879012626690125253a02')
            and source[0x19C1B1C:0x19C1B30] == source[0xE18048:0xE1805C]
            == bytes.fromhex('1810000064155508000000000000000000000000')
            and all(next(word_sites(source, bank + location), None) is None
                    for bank in (0x08000000, 0x0A000000, 0x0C000000)
                    for location in (PYRE_SHADOW_INFO, PYRE_SHADOW_INFO + 4)))


def _pointer(source, at, size):
    target = struct.unpack_from("<I", source, at)[0] - GBA_BASE
    if target < 0 or target + size > len(source):
        raise RomError(f"Encounter pointer at 0x{at:X} is outside the ROM")
    return target


@lru_cache(maxsize=1)
def _source_layout(source):
    metadata = {HEADERS: source[HEADERS:HEADERS + HEADER_COUNT * HEADER_STRIDE + 4]}
    if metadata[HEADERS][-4:] != b"\xff\xff\0\0":
        raise RomError("Encounter header terminator differs from reviewed source")
    tables, payload_refs, spans, counts = {}, {}, [], Counter()
    for index in range(HEADER_COUNT):
        at = HEADERS + index * HEADER_STRIDE
        map_id = tuple(source[at:at + 2])
        for kind_index, (kind, count) in enumerate(KINDS):
            field = at + 4 + kind_index * 4
            if source[field:field + 4] == bytes(4):
                continue
            info = _pointer(source, field, 8)
            payload = _pointer(source, info + 4, count * 4)
            slots = tuple(struct.iter_unpack("<BBH", source[payload:payload + count * 4]))
            # Native rate is a byte, not a percentage (source includes 128/155/170).
            if source[info] == 0 or any(
                    not 1 <= lo <= hi <= 100 or not 1 <= species < SOURCE_COUNT
                    for lo, hi, species in slots):
                raise RomError("Encounter source levels, rate or species differ")
            metadata[info] = source[info:info + 8]
            payload_refs.setdefault(payload, set()).add(info + 4)
            spans.append((payload, payload + count * 4, kind))
            counts[kind] += 1
            if kind == "land":
                row = tables.setdefault(payload, {"payload": payload, "slots": slots, "maps": []})
                row["maps"].append(map_id)
    for payload, row in tables.items():
        references = {at for at in word_sites(source, GBA_BASE + payload)
                      if not _inert_pyre_reference(source, payload, at)}
        row["unclassified_references"] = sorted(references - payload_refs[payload])
        overlap = any(payload < end and start < payload + 48
                      and (start, end, kind) != (payload, payload + 48, "land")
                      for start, end, kind in spans)
        row["eligible"] = references == payload_refs[payload] and not overlap
        row["interior_reference_excluded"] = payload in INTERIOR_REFERENCE_PAYLOADS
        row["candidate_eligible"] = row["eligible"] and not row["interior_reference_excluded"]
    return metadata, tables, counts


class WildEncounters:
    def __init__(self, rom, adapter):
        if (rom.sha256 != VERIFIED_SHA256 or getattr(adapter, "id", None) != "ultimate-emerald-55"
                or getattr(adapter, "rom", None) is not rom):
            raise RomError("Wild encounters require the verified UE55 ROM and its adapter")
        self.rom, self.adapter = rom, adapter
        from . import early_encounters, native_cave_encounters, native_coastal_encounters, native_fishing_encounters
        early_encounters.authorize(rom)
        native_cave_encounters.authorize(rom)
        native_coastal_encounters.authorize(rom)
        native_fishing_encounters.authorize(rom)
        self._metadata, self._tables, self._kind_counts = _source_layout(rom.source)
        for at, expected in EVIDENCE:
            if rom.source[at:at + len(bytes.fromhex(expected))] != bytes.fromhex(expected):
                raise RomError("Native encounter species reader differs")
        for row in self._tables.values():
            if row["eligible"]:
                for slot in range(12):
                    at = row["payload"] + slot * 4 + 2
                    if not rom._writable(at, at + 2):
                        rom.authorize(at, at + 2, "UE55 verified land encounter species")

    def _species(self, row):
        return [struct.unpack("<H", self.rom.read(row["payload"] + slot * 4 + 2, 2))[0]
                for slot in range(12)]

    def _native_maximum(self):
        values = [struct.unpack("<I", self.rom.read(at, 4))[0] for at in LIMITS]
        if values[0] == values[1] and values[0] >= SOURCE_COUNT + MAX_NEW_SPECIES:
            from .native_next103_species import grown_layout

            if grown_layout(self.rom) is not None:
                return min(self.adapter.species_count - 1, values[0])
        if values[0] != values[1] or not SOURCE_COUNT <= values[0] < SOURCE_COUNT + MAX_NEW_SPECIES:
            raise RomError("Reviewed species native limits are inconsistent")
        return min(self.adapter.species_count - 1, values[0])

    def validate(self):
        from . import early_encounters, native_cave_encounters, native_coastal_encounters, native_fishing_encounters
        issues = []
        def error(message):
            issues.append({"severity": "error", "message": message})
        for at, expected in self._metadata.items():
            actual = self.rom.read(at, len(expected))
            if at == early_encounters.INFO:
                actual, expected = actual[:4], expected[:4]
            if actual != expected:
                error(f"Encounter headers/rates/pointers changed at 0x{at:X}")
        issues.extend(early_encounters.validate(self.rom))
        issues.extend(native_coastal_encounters.validate(self.rom))
        issues.extend(native_fishing_encounters.validate(self.rom))
        for at in HEADER_REFERENCES:
            if self.rom.read(at, 4) != struct.pack("<I", GBA_BASE + HEADERS):
                error(f"Native encounter table reference changed at 0x{at:X}")
        for at, expected in EVIDENCE:
            if self.rom.read(at, len(bytes.fromhex(expected))) != bytes.fromhex(expected):
                error(f"Native encounter species reader changed at 0x{at:X}")
        try:
            maximum = self._native_maximum()
        except RomError as exc:
            error(str(exc))
            maximum = 0
        for row in self._tables.values():
            current = self._species(row)
            original = {species for _, _, species in row["slots"]}
            if not original <= set(current):
                error(f"Encounter edit removed an original species at 0x{row['payload']:X}")
            if any(not 1 <= species <= maximum or species == 412 for species in current):
                error(f"Encounter species exceeds active/native limits at 0x{row['payload']:X}")
            for slot, (lo, hi, _) in enumerate(row["slots"]):
                if self.rom.read(row["payload"] + slot * 4, 2) != bytes((lo, hi)):
                    error(f"Encounter levels changed at 0x{row['payload'] + slot * 4:X}")
            if (not row["eligible"] and current != [species for _, _, species in row["slots"]]
                    and not native_cave_encounters.accepts(row, current)):
                error(f"Unclassified/shared encounter payload changed at 0x{row['payload']:X}")
            if row["interior_reference_excluded"] and current != [species for _, _, species in row["slots"]]:
                issues.append({"severity": "warning", "message":
                               f"Legacy encounter edit has unclassified interior references at 0x{row['payload']:X}; undo it or rebuild from an unaffected project"})
        return issues

    def plan(self, species_ids, *, balanced=False):
        if (not isinstance(species_ids, (list, tuple)) or not species_ids
                or len(species_ids) > MAX_NEW_SPECIES
                or any(type(value) is not int or value == 412 for value in species_ids)
                or len(set(species_ids)) != len(species_ids)):
            raise RomError(f"Encounter selection requires 1..{MAX_NEW_SPECIES} unique species IDs")
        issues = self.validate()
        if issues:
            raise RomError(issues[0]["message"])
        maximum = self._native_maximum()
        if any(not 1 <= value <= maximum for value in species_ids):
            raise RomError(f"Encounter species must fit active tables and reviewed native maximum {maximum}")
        existing, candidates = set(), []
        for row in self._tables.values():
            current = self._species(row)
            existing.update(current)
            if not row["candidate_eligible"]:
                continue
            remaining = Counter(current)
            original = {species for _, _, species in row["slots"]}
            for slot in reversed(range(12)):
                species = current[slot]
                if species in original and remaining[species] > 1:
                    remaining[species] -= 1
                    candidates.append({"offset": row["payload"] + slot * 4 + 2,
                                       "payload": row["payload"], "slot": slot, "before": species,
                                       "levels": list(row["slots"][slot][:2]),
                                       "maps": [list(pair) for pair in row["maps"]]})
        if balanced:
            per_table = Counter()
            def round_number(row):
                rank = per_table[row["payload"]]
                per_table[row["payload"]] += 1
                return rank
            candidates.sort(key=round_number)
        needed = [species for species in species_ids if species not in existing]
        return {"format": "ue55-wild-encounter-plan-1", "ok": len(needed) <= len(candidates),
                "source_sha256": self.rom.sha256, "requested": list(species_ids),
                "already_present": [species for species in species_ids if species in existing],
                "available_duplicate_slots": len(candidates), "needed": len(needed),
                "placements": [{**slot, "species": species} for slot, species in zip(candidates, needed)],
                "original_species_preserved": True, "levels_preserved": True,
                "encounter_probabilities_changed": bool(needed),
                "map_reachability_verified": False, "capture_save_verified": False}

    def apply(self, species_ids, *, balanced=False):
        report = self.plan(species_ids, balanced=balanced)
        if not report["ok"]:
            raise RomError("Insufficient private duplicate land slots; no encounters were written")
        with self.rom.transaction("Add species to verified duplicate land encounter slots"):
            for row in report["placements"]:
                if self.rom.read(row["offset"], 2) != struct.pack("<H", row["before"]):
                    raise RomError("Encounter plan became stale")
                self.rom.write(row["offset"], struct.pack("<H", row["species"]))
            issues = self.validate()
            if issues:
                raise RomError(issues[0]["message"])
        return {**report, "structurally_verified": True, "written": len(report["placements"])}
