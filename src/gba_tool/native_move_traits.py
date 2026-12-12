"""Relocate verified UE55 u16 move-membership lists without new battle code.

Membership is checked by the real Thumb routine at 0x1D5F040. These lists
control critical hits, Iron Fist, Sharpness, Sheer Force, sound and thawing moves; they do not create
the moves' other effects. The source Sheer Force list contains duplicates,
which are deliberately preserved along with every original entry.
"""

import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MAX_MOVE_ID = 1029
MEMBERSHIP_HELPER = 0x1D5F040
# (retained index, duplicate index, original move, new move). The pinned
# Scarlet/Violet move data enables Sheer Force for Sparkling Aria, Order Up
# and Electro Shot, while their existing scripts preserve the required effects.
SHEER_FORCE_INTERACTIONS = ((173, 188, 909, 627), (174, 189, 910, 943), (176, 190, 915, 992))
# Original table, sole native pointer, original number of entries (without FFFF).
TABLES = {
    "minimize": (0x1D7411A, (0x1D489BC, 0x1D60430, 0x1D893C8), 8),
    "critical": (0x1D74190, 0x1D5DDE0, 6),
    "thaw": (0x1D741A6, (0x1D56F20, 0x1D57314), 9),
    "punching": (0x1D743BE, 0x1D5F348, 18),
    "slicing": (0x1D74396, 0x1D5F338, 19),
    "sheer_force": (0x1D74204, 0x1D5F34C, 200),
    "sound": (0x1D7444C, (0x1D469C0, 0x1D4EF5C, 0x1D4F2CC, 0x1D5B894,
                          0x1D5F364, 0x1D5F5C4, 0x1D6A33C, 0x1D6D3C8,
                          0x1D71A28, 0x1D893CC), 28),
}
EVIDENCE = (
    (MEMBERSHIP_HELPER, "054a0b88934204d002318342f9d1012000e000207047"),
    (0x1D5DC5C, "6049300001f0eef9002819d1"),
    (0x1D5F1A8, "67493000fff748ff00286dd1"),
    (0x1D5F262, "3000fff7ecfe002818d10ee0"),
    (0x1D5F1B6, "65493000fff741ff002864d0"),
    (0x1D4893E, "1f49200016f07dfb002809d1"),
    (0x1D6035A, "35490398fef76ffe002805d0"),
    (0x1D56D7A, "694d634e2900308808f05df90028e9d1"),
    (0x1D571EA, "4a49188807f027ff002809d0"),
)


def _references(reference):
    return (reference,) if isinstance(reference, int) else reference


class NativeMoveTraits:
    def __init__(self, rom):
        if rom.sha256 != VERIFIED_SHA256:
            raise RomError("Native move traits require the verified UE55 source ROM")
        self.rom = rom
        self.original = {}
        for at, expected in EVIDENCE:
            raw = bytes.fromhex(expected)
            if rom.source[at:at + len(raw)] != raw:
                raise RomError(f"Native move trait instructions differ at 0x{at:X}")
        for kind, (table, reference, count) in TABLES.items():
            pointer = struct.pack("<I", GBA_BASE + table)
            locations = []
            position = rom.source.find(pointer)
            while position != -1:
                locations.append(position)
                position = rom.source.find(pointer, position + 1)
            # The original sound table address also appears across unrelated instructions.
            expected = sorted((*_references(reference), *([0x1D36C95] if kind == "sound" else [])))
            if locations != expected:
                raise RomError(f"Native {kind} list lost its sole verified reference or reviewed reference set")
            members = struct.unpack_from(f"<{count + 1}H", rom.source, table)
            if members[-1] != 65535 or any(not 1 <= ident <= MAX_MOVE_ID for ident in members[:-1]):
                raise RomError(f"Native {kind} list has invalid entries or termination")
            self.original[kind] = members[:-1]
        # Authorization precedes project journal replay; current pointers may already be relocated.
        for _, reference, _ in TABLES.values():
            for at in _references(reference):
                if not rom._writable(at, at + 4):
                    rom.authorize(at, at + 4, "UE55 native move trait list reference")

    def _read(self, kind):
        table, reference, count = TABLES[kind]
        references = _references(reference)
        start = self.rom.pointer(references[0])
        if any(self.rom.pointer(at) != start for at in references):
            raise RomError(f"Native {kind} list references disagree")
        if start % 2:
            raise RomError(f"Native {kind} list must be halfword aligned")
        # A relocated list must still have exactly the one reviewed native
        # consumer. Recheck the live image, not only the untouched source.
        needle = struct.pack("<I", GBA_BASE + start)
        data = self.rom.data
        locations = []
        position = data.find(needle)
        while position != -1:
            locations.append(position)
            position = data.find(needle, position + 1)
        expected = sorted((*references, *([0x1D36C95] if kind == "sound" and start == table else [])))
        if locations != expected:
            raise RomError(f"Native {kind} list lost its sole verified reference or reviewed reference set")
        if start == table:
            end = start + (count + 1) * 2
        else:
            end = next((b for a, b in self.rom.allocations if a == start), None)
            if end is None or (end - start) % 2 or not 2 <= end - start <= (MAX_MOVE_ID + count + 1) * 2:
                raise RomError(f"Native {kind} list requires one complete bounded allocation")
        raw = self.rom.read(start, end - start)
        members = struct.unpack(f"<{len(raw) // 2}H", raw)
        original = self.original[kind]
        added = members[len(original):-1]
        expected = list(original)
        # shortcut: use one redundant Sheer Force entry for Mortal Spin until the list can grow.
        if (kind == "sheer_force" and len(members) > 186 and original[171] == original[186] == 906
                and members[186] == 953):
            expected[186] = 953
            if 953 in added:
                raise RomError("Native sheer_force list contains duplicate Mortal Spin")
        # shortcut: reuse one redundant entry for Upper Hand until the list can grow.
        if (kind == "sheer_force" and len(members) > 187 and original[172] == original[187] == 907
                and members[187] == 1005):
            expected[187] = 1005
            if 1005 in added:
                raise RomError("Native sheer_force list contains duplicate Upper Hand")
        # shortcut: duplicate the preceding entry until this fixed-size native list can shrink.
        if (kind == "sheer_force" and len(members) > 110 and original[109:111] == (552, 573)
                and members[110] == 552):
            expected[110] = 552
            if 573 in added:
                raise RomError("Native sheer_force list restores Freeze-Dry")
        if kind == "sheer_force":
            for retained, duplicate, old, new in SHEER_FORCE_INTERACTIONS:
                if len(members) > duplicate and members[duplicate] == new:
                    if expected[retained] != old or expected[duplicate] != old or new in added:
                        raise RomError(f"Native sheer_force duplicate slot differs for move {new}")
                    expected[duplicate] = new
        if (members[-1] != 65535 or members[:len(original)] != tuple(expected)
                or any(not 1 <= ident <= MAX_MOVE_ID for ident in members[:-1])
                or len(added) != len(set(added)) or set(added).intersection(original)):
            raise RomError(f"Native {kind} list lost an original entry, has duplicates or lacks FFFF")
        return {"offset": start, "members": list(members[:-1])}

    @property
    def layout(self):
        return {kind: self._read(kind) for kind in TABLES}

    @property
    def active(self):
        return any(self.rom.pointer(_references(reference)[0]) != table for table, reference, _ in TABLES.values())

    def _allocate(self, size, reference):
        # Do not place a new table at an address already encoded elsewhere in
        # the ROM. Even incidental pointer-shaped data stays conservatively
        # excluded; no inferred ownership exception is needed.
        data = self.rom.data
        for start, end, _ in self.rom.free_ranges + [(a, b, 255) for a, b in self.rom.recycled_ranges]:
            candidate = (start + 3) & -4
            while candidate + size <= end:
                overlaps = [(a, b) for a, b in self.rom.allocations
                            if candidate < b and a < candidate + size]
                if overlaps:
                    candidate = (max(b for _, b in overlaps) + 3) & -4
                    continue
                needle = struct.pack("<I", GBA_BASE + candidate)
                first = data.find(needle)
                if first < 0:
                    return self.rom.allocate(size, at=candidate)
                candidate += 4
        raise RomError("No approved free space fits a uniquely referenced native move list")

    def extend(self, additions):
        """Append IDs atomically, retaining source order and any previous extensions."""
        if not isinstance(additions, dict) or set(additions) - TABLES.keys():
            raise RomError("Move traits must be a mapping of verified trait names to move ID lists")
        for kind, ids in additions.items():
            if (not isinstance(ids, (list, tuple))
                    or any(type(ident) is not int or not 1 <= ident <= MAX_MOVE_ID for ident in ids)):
                raise RomError(f"Native {kind} IDs must be integers in 1..{MAX_MOVE_ID}")
        current = self.layout
        with self.rom.transaction("Extend native move traits"):
            for kind, ids in additions.items():
                members = list(current[kind]["members"])
                for ident in ids:
                    if ident not in members:
                        members.append(ident)
                if members == current[kind]["members"]:
                    continue
                table, reference, _ = TABLES[kind]
                old = current[kind]["offset"]
                if old != table:
                    self.rom.release(old, old + (len(current[kind]["members"]) + 1) * 2)
                raw = struct.pack(f"<{len(members) + 1}H", *members, 65535)
                new = self._allocate(len(raw), reference)
                self.rom.write(new, raw)
                for at in _references(reference):
                    self.rom.write_pointer(at, new)
            result = self.layout
        return result

    def install_sheer_force_interactions(self):
        """Fill the three verified redundant slots in the installed Sheer Force table."""
        current = self._read("sheer_force")
        members = current["members"]
        changes = []
        for retained, duplicate, old, new in SHEER_FORCE_INTERACTIONS:
            if new in members:
                continue
            if members[retained] != old or members[duplicate] != old:
                raise RomError(f"Native sheer_force duplicate slot differs for move {new}")
            changes.append((current["offset"] + duplicate * 2, struct.pack("<H", new)))
        if not changes:
            return current
        with self.rom.transaction("Install three native Sheer Force interactions"):
            for offset, value in changes:
                self.rom.write(offset, value)
            result = self._read("sheer_force")
        return result

    def validate(self):
        try:
            self.layout
            return []
        except (RomError, struct.error) as error:
            return [{"severity": "error", "message": f"native move traits: {error}"}]
