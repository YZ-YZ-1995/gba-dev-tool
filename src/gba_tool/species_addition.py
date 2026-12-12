"""One fingerprint-locked species extension, using verified allocation pools.

The new ID is 1200. It starts from source species 1, shares its existing assets
and dex entry, and owns independent species/evolution/learnset/compatibility rows.
Native evidence and the deliberately excluded byte matches are documented in
docs/rom-internals.md. No run of FF bytes is granted allocation permission.
"""

import struct

from .rom import GBA_BASE, RomError


SOURCE_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
SOURCE_COUNT, NEW_ID, TEMPLATE_ID = 1200, 1200, 1
# Each range includes species zero. All bases come from this ROM's native reads.
TABLES = {
    "species": (0xF186E0, 28), "species_names": (0xF2B790, 11),
    "species_abilities": (0x17A0000, 6), "evolutions": (0xF387C0, 40),
    "level_up": (0x1D89518, 4), "tm": (0xFCD8F4, 16), "tutor": (0x1750000, 16),
    "front": (0xF20A20, 8), "back": (0xF22FA0, 8),
    "normal": (0xF25520, 8), "shiny": (0xF27AA0, 8),
    "icon": (0xF2A020, 4), "icon_palette": (0xF2B2E0, 1),
    "front_coords": (0xF44340, 4), "back_coords": (0xF45600, 4),
    "footprints": (0xF47220, 4), "elevation": (0xF4F560, 1),
    "back_anim": (0xF51F90, 1), "frames": (0xF52440, 4),
}
REFERENCE_COUNTS = dict(zip(TABLES, (74, 131, 5, 7, 14, 4, 1, 42, 15, 5, 3, 3, 13, 15, 11, 1, 4, 1, 5)))
# These are data bytes resembling a pointer, without a native reference.
EXCLUDED_BASE_MATCHES = {"species_abilities": {0xFC6076}, "tutor": {0x12A14DC}}
EXTRA_REFERENCES = {
    "species": ((0x6EB7C, 12), (0x6EBA0, 14), (0x70A08, 17), (0x70AA4, 17)),
    # Text-pointer records, with monotonically increasing selector bytes 0..17.
    "species_names": tuple((at, None) for at in range(0x18795A0, 0x1879630, 8)),
}
# The first loop exits BEFORE processing the equal index; the others use <=.
COUNT_PATCHES = {0x1D00210: (1199, 1201), 0x1D45340: (1199, 1200),
                 0x1F006DC: (1199, 1200), 0x1F01CBC: (1199, 1200)}
NATIONAL_MAP, REGIONAL_MAP = 0xF50370, 0xF51630
FRONT_ANIM, FRONT_DELAY, CRY_MAP = 0xF468C0, 0xF46D70, 0xF4FA10
FIXED_NEW_BYTES = {
    NATIONAL_MAP + (NEW_ID - 1) * 2: (NATIONAL_MAP, 2),
    REGIONAL_MAP + (NEW_ID - 1) * 2: (REGIONAL_MAP, 2),
    FRONT_ANIM + NEW_ID - 1: (FRONT_ANIM, 1),
    FRONT_DELAY + NEW_ID - 1: (FRONT_DELAY, 1),
}
CRY_NEW_OFFSET = CRY_MAP + (NEW_ID - 277) * 2
ANCILLARY = ("front_coords", "back_coords", "footprints", "elevation", "back_anim", "frames")


def _matches(data, value):
    needle, at = struct.pack("<I", value), 0
    while (at := data.find(needle, at)) >= 0:
        yield at
        at += 1


def reference_map(source):
    """Return reviewed base and interior references, preserving byte addends."""
    result = {}
    for key, (base, _) in TABLES.items():
        refs = {at: 0 for at in _matches(source, GBA_BASE + base)
                if at not in EXCLUDED_BASE_MATCHES.get(key, ())}
        if len(refs) != REFERENCE_COUNTS[key]:
            raise RomError(f"Species {key} reference evidence differs")
        for at, addend in EXTRA_REFERENCES.get(key, ()):
            actual = struct.unpack_from("<I", source, at)[0] - GBA_BASE - base
            if addend is not None and actual != addend:
                raise RomError(f"Species {key} interior reference differs")
            if not 0 <= actual < SOURCE_COUNT * TABLES[key][1]:
                raise RomError("Species interior pointer is outside its reviewed table")
            refs[at] = actual
        result[key] = refs
    return result


class SpeciesAddition:
    """Native layout is read from ROM bytes, so undo/replay need no side metadata."""

    def __init__(self, rom, adapter=None):
        if rom.sha256 != SOURCE_SHA256 or len(rom.source) != 0x2000000:
            raise RomError("Species addition requires the exact verified UE55 source")
        self.rom, self.adapter = rom, adapter
        self.references = reference_map(rom.source)
        for at, (old, _) in COUNT_PATCHES.items():
            if struct.unpack_from("<I", rom.source, at)[0] != old:
                raise RomError("Species native count evidence differs")
        # Authorize only reviewed literals and the otherwise inaccessible new map
        # slots; current table/resource regions remain owned by their managers.
        ranges = [(at, at + 4) for refs in self.references.values() for at in refs]
        ranges += [(at, at + 4) for at in COUNT_PATCHES]
        ranges += [(at, at + size) for at, (_, size) in FIXED_NEW_BYTES.items()]
        ranges += [(CRY_NEW_OFFSET, CRY_NEW_OFFSET + 2)]
        for start, end in sorted(ranges):
            self._authorize_uncovered(start, end)

    def _authorize_uncovered(self, start, end):
        cursor = start
        for a, b, _ in sorted(self.rom.regions):
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                self.rom.authorize(cursor, a, "UE55 verified species extension")
            cursor = max(cursor, b)
        if cursor < end:
            self.rom.authorize(cursor, end, "UE55 verified species extension")

    @property
    def layout(self):
        return {key: self.offset(key) for key in self.references}

    def offset(self, key):
        refs = self.references[key]
        at = next(iter(refs))
        return self.rom.pointer(at) - refs[at]

    @property
    def active(self):
        return self.rom.pointer(0x1BC) != TABLES["species"][0]

    @property
    def new_id_count(self):
        """Number of added species IDs, recovered from native count literals."""
        from .capacity import new_id_count
        return new_id_count(self.rom, "species") if self.active else 0

    @property
    def can_add(self):
        try:
            return not self.active and not self.validate()
        except RomError:
            return False

    def prepare(self):
        """A concrete read-only plan; its output grants no writable free space."""
        return {
            "source_sha256": SOURCE_SHA256, "new_id": NEW_ID, "template_id": TEMPLATE_ID,
            "active": self.active, "new_id_count": self.new_id_count,
            "requires_approved_arena": True,
            "allocation_bytes": sum((SOURCE_COUNT + max(1, self.new_id_count)) * stride + 3
                                    for _, stride in TABLES.values()),
            "tables": {key: {"offset": base, "stride": stride, "old_count": SOURCE_COUNT,
                              "new_count": SOURCE_COUNT + max(1, self.new_id_count),
                              "references": [{"offset": at, "addend": addend,
                                              "before": self.rom.source[at:at + 4].hex()}
                                             for at, addend in self.references[key].items()]}
                       for key, (base, stride) in TABLES.items()},
            "count_patches": [{"offset": at, "before": old, "after": new}
                              for at, (old, new) in COUNT_PATCHES.items()],
            "limits": ["Exactly one added species; baseline is source species 1.",
                       "Existing national dex entry 1 and its save flags are shared.",
                       "The initial egg-move list is empty; animation data is copied, not newly scripted.",
                       "Gameplay and hardware regression remain required."],
        }

    def _frames_folded(self):
        recovery = getattr(self, "space_recovery", None)
        frames = getattr(recovery, "frames", None)
        return bool(frames is not None and frames.active)

    def add_species(self, fields=None):
        fields = {} if fields is None else fields
        if not isinstance(fields, dict):
            raise RomError("New species fields must be an object")
        if fields and self.adapter is None:
            raise RomError("Editing new species fields requires the connected adapter")
        if self.active:
            raise RomError("The verified one-species extension is already active")
        errors = self.validate()
        if errors:
            raise RomError(errors[0]["message"])
        with self.rom.transaction("Add new species ID 1200"):
            snapshots = {}
            for key, (base, stride) in TABLES.items():
                data = self.rom.read(base, SOURCE_COUNT * stride)
                if key == "frames" and self._frames_folded():
                    # Automatic space recovery folds this table of 1200 identical
                    # frame pointers and retires its tail as allocation space.
                    # Native readers were patched to use the constant in slot 0,
                    # so no per-species row is live any more. Rebuild the table
                    # from the reviewed source constants instead of copying the
                    # rewritten tail; otherwise the relocated 1201-row table
                    # would contain recycled bytes and fail the byte-exact check.
                    if data[:4] != self.rom.source[base:base + 4]:
                        raise RomError("Frame table constant slot changed after recovery")
                    data = self.rom.source[base:base + SOURCE_COUNT * stride]
                snapshots[key] = data
            recovery = getattr(self, "space_recovery", None)
            if recovery is not None and recovery.active:
                recovery.retire_tables([(base, base + SOURCE_COUNT * stride)
                                        for base, stride in TABLES.values()])
            # Large tables first let adjacent retired owners form usable pools.
            for key in sorted(TABLES, key=lambda key: TABLES[key][1], reverse=True):
                base, stride = TABLES[key]
                new_base = self.rom.allocate((SOURCE_COUNT + 1) * stride)
                row = bytearray(self.rom.source[base + stride:base + stride * 2])
                if key in ("front", "back", "normal", "shiny"):
                    struct.pack_into("<H", row, 6 if key in ("front", "back") else 4, NEW_ID)
                self.rom.write(new_base, snapshots[key] + row)
                for at, addend in self.references[key].items():
                    self.rom.write_pointer(at, new_base + addend)
            for at, (_, new) in COUNT_PATCHES.items():
                self.rom.write(at, struct.pack("<I", new))
            for at, (source_at, size) in FIXED_NEW_BYTES.items():
                self.rom.write(at, self.rom.source[source_at:source_at + size])
            self.rom.write(CRY_NEW_OFFSET, b"\0\0")
            if fields:
                self.adapter.update_record("species", NEW_ID, fields)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return NEW_ID

    def validate(self):
        issues = []
        try:
            active = self.active
            count = self.new_id_count
            layout = self.layout
            from .native_next103_species import FIRST_ID, grown_layout
            extension = grown_layout(self.rom) if SOURCE_COUNT + count > FIRST_ID else None
            legacy_count = FIRST_ID - SOURCE_COUNT if extension is not None else count
            for key, (source_base, stride) in TABLES.items():
                base = layout[key]
                folded_constant = key == "frames" and self._frames_folded() and (base, base + 4) in self.rom.allocations
                if active:
                    end = base + (4 if folded_constant else (SOURCE_COUNT + count) * stride)
                    if not any(a <= base < end <= b for a, b in self.rom.allocations):
                        raise RomError(f"Expanded species {key} table has no matching approved allocation")
                elif base != source_base:
                    raise RomError("Partially changed species layout")
                for at, addend in self.references[key].items():
                    if self.rom.pointer(at) != base + addend:
                        raise RomError(f"Inconsistent native species {key} reference at 0x{at:X}")
                if active and key in ANCILLARY:
                    # One template row per added ID, exactly as add_species()
                    # writes for the first ID and capacity.apply() for the rest.
                    expected = self.rom.source[source_base:source_base + SOURCE_COUNT * stride]
                    expected += self.rom.source[source_base + stride:source_base + stride * 2] * legacy_count
                    if folded_constant:
                        expected = expected[:4]
                    elif key in ("front_coords", "back_coords", "elevation"):
                        from .starter_geometry import matches as starter_matches
                        from .battle_geometry import matches as battle_matches
                        expected = bytearray(expected)
                        for species in range(SOURCE_COUNT, SOURCE_COUNT + legacy_count):
                            start = species * stride
                            actual = self.rom.read(base + start, stride)
                            if (actual != expected[start:start + stride]
                                    and ((key != "elevation" and starter_matches(self.rom, layout, key, species, actual))
                                         or battle_matches(self.rom, layout, key, species, actual))):
                                expected[start:start + stride] = actual
                    if self.rom.read(base, len(expected)) != expected:
                        raise RomError(f"Unsupported species {key} animation/geometry data change")
            for at, (old, _) in COUNT_PATCHES.items():
                expected = (1200 + count if at == 0x1D00210 else 1199 + count) if active else old
                if self.rom.read(at, 4) != struct.pack("<I", expected):
                    raise RomError(f"Invalid native species count at 0x{at:X}")
            for at, (source_at, size) in FIXED_NEW_BYTES.items():
                expected_at = source_at if active else at
                current_at = at
                if active and count > 1:
                    from .capacity import MAPPING_TABLES
                    entry = next(entry for entry in MAPPING_TABLES.values() if entry["base"] == source_at)
                    current_at = self.rom.pointer(entry["refs"][0]) + (NEW_ID - 1) * size
                if self.rom.read(current_at, size) != self.rom.source[expected_at:expected_at + size]:
                    from . import dex_alias_guard, native_dex_entries
                    if (active and legacy_count == dex_alias_guard.COUNT and source_at == NATIONAL_MAP
                            and ((native_dex_entries.recognize(self.rom)
                                  and not native_dex_entries.validate(self))
                                 or dex_alias_guard.matches(self))):
                        continue
                    raise RomError(f"Invalid species mapping/animation byte at 0x{at:X}")
            if not active and self.rom.read(CRY_NEW_OFFSET, 2) != self.rom.source[CRY_NEW_OFFSET:CRY_NEW_OFFSET + 2]:
                raise RomError("Species 1200 cry mapping changed before extension")
        except (RomError, struct.error) as exc:
            issues.append({"severity": "error", "message": f"Species extension: {exc}"})
        return issues
