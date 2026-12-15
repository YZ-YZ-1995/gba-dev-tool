"""Bounded ROM writes, explicit allocation and atomic undoable transactions."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import struct

MAX_ROM_SIZE = 0x2000000
GBA_BASE = 0x08000000


class RomError(ValueError):
    pass


@dataclass
class Change:
    offset: int
    before: bytes
    after: bytes
    allocations: list[tuple[int, int]] | None = None
    recycled: list[tuple[int, int]] | None = None


@dataclass
class Transaction:
    label: str
    changes: list[Change] = field(default_factory=list)
    allocations_before: list[tuple[int, int]] = field(default_factory=list)
    allocations_after: list[tuple[int, int]] = field(default_factory=list)
    recycled_before: list[tuple[int, int]] = field(default_factory=list)
    recycled_after: list[tuple[int, int]] = field(default_factory=list)
    allocation_events: list[tuple[int, str, int, int]] = field(default_factory=list)
    # Reconstructed from the resource's validated edit plan during replay.
    # Never trust a serialized permission or turn it into general ROM access.
    verified_writes: frozenset[tuple[int, bytes]] = frozenset()


class RomImage:
    @classmethod
    def from_file(cls, path):
        path = Path(path)
        if not 0xC0 <= path.stat().st_size <= MAX_ROM_SIZE:
            raise RomError("ROM must be between 192 bytes and 32 MiB")
        with path.open("rb") as stream:
            return cls(stream.read(MAX_ROM_SIZE + 1))

    def __init__(self, data: bytes):
        if not 0xC0 <= len(data) <= MAX_ROM_SIZE:
            raise RomError("ROM must be between 192 bytes and 32 MiB")
        self.source = bytes(data)
        self._source_fingerprint = None
        self._data = bytearray(data)
        self._snapshot = self.source
        self.regions: list[tuple[int, int, str]] = []
        self.free_ranges: list[tuple[int, int, int]] = []
        self.recycled_ranges: list[tuple[int, int]] = []
        self.allocations: list[tuple[int, int]] = []
        self.history: list[Transaction] = []
        self.future: list[Transaction] = []
        self._pending: Transaction | None = None

    def __getstate__(self):
        # These byte views are derived from the ROM and may include temporary validation overlays.
        state = vars(self).copy()
        state["_snapshot"] = None
        state.pop("_next103_legacy_view", None)
        return state

    @property
    def data(self):
        if self._snapshot is None:
            self._snapshot = bytes(self._data)
        return self._snapshot

    @property
    def sha256(self):
        source = self.source
        cached = self._source_fingerprint
        if cached is not None and cached[0] is source:
            return cached[1]
        digest = hashlib.sha256(source).hexdigest()
        if isinstance(source, bytes):
            self._source_fingerprint = source, digest
        return digest

    def _bounds(self, offset, size):
        if type(offset) is not int or type(size) is not int or offset < 0 or size < 0 or offset + size > len(self._data):
            raise RomError(f"ROM range out of bounds: {offset!r} + {size!r}")

    def read(self, offset, size):
        self._bounds(offset, size)
        return bytes(self._data[offset:offset + size])

    def authorize(self, start, end, label):
        self._bounds(start, end - start)
        if start == end or not label:
            raise RomError("A writable region requires a nonempty range and evidence label")
        for a, b, name in self.regions:
            if (a, b, name) == (start, end, label):
                return
            if start < b and a < end:
                raise RomError(f"Region {label} overlaps {name}")
        if any(start < b and a < end for a, b, _ in self.free_ranges):
            raise RomError("Writable table overlaps approved free space")
        self.regions.append((start, end, label))

    def add_free_range(self, start, end, fill=255):
        self._bounds(start, end - start)
        if start == end or type(fill) is not int or not 0 <= fill <= 255:
            raise RomError("Invalid free range")
        if any(start < b and a < end for a, b, _ in self.regions + [(a, b, "free") for a, b, _ in self.free_ranges]):
            raise RomError("Free range overlaps a table or another free range")
        if self.source[start:end] != bytes([fill]) * (end - start) or self.read(start, end - start) != bytes([fill]) * (end - start):
            raise RomError("Approved free space must contain only the stated fill byte")
        self.free_ranges.append((start, end, fill))

    def allocate(self, size, alignment=4, *, at=None):
        if type(size) is not int or size <= 0 or type(alignment) is not int or alignment <= 0 or alignment & (alignment - 1):
            raise RomError("Allocation needs a positive size and power-of-two alignment")
        if at is not None:
            self._bounds(at, size)
            if at % alignment:
                raise RomError("Fixed allocation address is not aligned")
        if self._pending is None:
            with self.transaction("Allocate data"):
                return self.allocate(size, alignment, at=at)
        pools = self.free_ranges + [(a, b, 255) for a, b in self.recycled_ranges]
        if at is not None:
            for start, end, fill in pools:
                if start <= at < at + size <= end:
                    if any(at < b and a < at + size for a, b in self.allocations):
                        raise RomError("Fixed allocation overlaps an existing allocation")
                    if self.read(at, size) != bytes([fill]) * size:
                        raise RomError("Free-space contents changed")
                    self.allocations.append((at, at + size))
                    self._allocation_event("allocate", at, at + size)
                    return at
            raise RomError("Fixed allocation is outside approved or recycled space")
        for start, end, fill in pools:
            at = (start + alignment - 1) & -alignment
            for a, b in sorted(self.allocations) + [(end, end)]:
                if b <= at or a >= end and at + size > end:
                    continue
                if at + size <= min(a, end):
                    if self.read(at, size) != bytes([fill]) * size:
                        raise RomError("Free-space contents changed")
                    self.allocations.append((at, at + size))
                    self._allocation_event("allocate", at, at + size)
                    return at
                if at < b:
                    at = (b + alignment - 1) & -alignment
        raise RomError("No approved free space fits; a run of FF bytes alone is not proof of free space")

    def _allocation_event(self, action, start, end):
        self._pending.allocation_events.append((len(self._pending.changes), action, start, end))

    def release(self, start, end):
        """Return a superseded allocation to the reusable pool.

        Relocating a table leaves the previous copy unreferenced. Instead of
        leaking that space, the caller hands it back here. Which pool it returns
        to depends on where the allocation came from:

          * inside an approved free range -> clear to that range's fill byte and
            drop the allocation, so the arena simply has the space again;
          * inside preserved engine data -> clear and register as recycled.

        Both the byte changes and the allocation lists are part of the open
        transaction, so undo restores the old table.
        """
        self._bounds(start, end - start)
        span = (start, end)
        if span not in self.allocations:
            raise RomError("Only a whole registered allocation can be released")
        if self._pending is None:
            with self.transaction("Release superseded data"):
                self.release(start, end)
            return
        free = next(((a, b, fill) for a, b, fill in self.free_ranges
                     if a <= start and end <= b), None)
        retired = any(a <= start and end <= b for a, b in self.recycled_ranges)
        self.write(start, bytes([free[2] if free else 0xFF]) * (end - start),
                   "Clear superseded data")
        self.allocations.remove(span)
        if free is None and not retired:
            merged = []
            for a, b in sorted(self.recycled_ranges + [span]):
                if merged and merged[-1][1] == a:
                    merged[-1] = (merged[-1][0], b)
                else:
                    merged.append((a, b))
            self.recycled_ranges = merged
        self._allocation_event("release", start, end)

    def recycle(self, start, end):
        self._bounds(start, end - start)
        if start == end or not self._writable(start, end, allocations=[], recycled=[]):
            raise RomError("Only a nonempty, fully verified owned region can be recycled")
        if any(start < b and a < end for a, b in self.allocations + self.recycled_ranges):
            raise RomError("Recycled space overlaps an allocation or retired region")
        if self._pending is None:
            with self.transaction("Recycle verified data"):
                self.recycle(start, end)
            return
        self.write(start, b"\xff" * (end - start), "Clear retired data")
        ranges = sorted(self.recycled_ranges + [(start, end)])
        merged = []
        for a, b in ranges:
            if merged and merged[-1][1] == a:
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        self.recycled_ranges = merged
        self._allocation_event("recycle", start, end)

    def _active_regions(self, recycled=None, *, within=None):
        retired = self.recycled_ranges if recycled is None else recycled
        owned = self.regions
        if within is not None:
            left, right = within
            retired = [(a, b) for a, b in retired if a < right and left < b]
            owned = [(a, b, name) for a, b, name in owned if a < right and left < b]
        retired = sorted(retired)
        active = []
        for start, end, name in owned:
            cursor = start
            for a, b in retired:
                if a >= end:
                    break
                if b <= cursor:
                    continue
                if cursor < a:
                    active.append((cursor, a, name))
                cursor = max(cursor, b)
            if cursor < end:
                active.append((cursor, end, name))
        return active

    def _writable(self, start, end, allocations=None, recycled=None):
        allocations = self.allocations if allocations is None else allocations
        if start == end or any(a <= start and end <= b for a, b in allocations):
            return True
        ranges = [(a, b) for a, b, _ in self._active_regions(recycled, within=(start, end))]
        ranges.extend((a, b) for a, b in allocations if a < end and start < b)
        cursor = start
        for a, b in sorted(ranges):
            if a > cursor:
                break
            if b > cursor:
                cursor = b
            if cursor >= end:
                return True
        return False

    def write(self, offset, data, label="Edit ROM"):
        data = bytes(data)
        self._bounds(offset, len(data))
        verified = self._pending and (offset, data) in self._pending.verified_writes
        if not verified and not self._writable(offset, offset + len(data)) and not (
                data == b"\xff" * len(data)
                and self._writable(offset, offset + len(data), allocations=[], recycled=[])):
            raise RomError(f"Write at 0x{offset:X} is outside verified regions / allocated space")
        before = self.read(offset, len(data))
        if before == data:
            return
        if self._pending is None:
            with self.transaction(label):
                self.write(offset, data, label)
            return
        # Consecutive writes usually have the same permissions.
        previous = self._pending.changes[-1] if self._pending.changes else None
        allocations = (previous.allocations if previous and previous.allocations == self.allocations
                       else self.allocations.copy())
        recycled = (previous.recycled if previous and previous.recycled == self.recycled_ranges
                    else self.recycled_ranges.copy())
        self._pending.changes.append(Change(offset, before, data, allocations, recycled))
        self._data[offset:offset + len(data)] = data
        self._snapshot = None

    @contextmanager
    def transaction(self, label):
        regions, free_ranges = self.regions.copy(), self.free_ranges.copy()
        if self._pending is not None:
            pending = self._pending
            mark = len(pending.changes)
            event_mark = len(pending.allocation_events)
            allocations = self.allocations.copy()
            recycled = self.recycled_ranges.copy()
            try:
                yield
            except BaseException:
                for change in reversed(pending.changes[mark:]):
                    self._data[change.offset:change.offset + len(change.before)] = change.before
                del pending.changes[mark:]
                del pending.allocation_events[event_mark:]
                self.allocations = allocations
                self.recycled_ranges = recycled
                self.regions, self.free_ranges = regions, free_ranges
                self._snapshot = None
                raise
            return
        pending = Transaction(label, allocations_before=self.allocations.copy(),
                              recycled_before=self.recycled_ranges.copy())
        self._pending = pending
        try:
            yield
        except BaseException:
            for change in reversed(pending.changes):
                self._data[change.offset:change.offset + len(change.before)] = change.before
            self.allocations = pending.allocations_before.copy()
            self.recycled_ranges = pending.recycled_before.copy()
            self.regions, self.free_ranges = regions, free_ranges
            self._snapshot = None
            raise
        else:
            pending.allocations_after = self.allocations.copy()
            pending.recycled_after = self.recycled_ranges.copy()
            if (pending.changes or pending.allocations_before != pending.allocations_after
                    or pending.recycled_before != pending.recycled_after):
                self.history.append(pending)
                self.future.clear()
        finally:
            self._pending = None

    def undo(self):
        if self._pending is not None:
            raise RomError("Cannot undo an open transaction")
        if not self.history:
            raise RomError("Nothing to undo")
        entry = self.history.pop()
        for c in reversed(entry.changes):
            self._data[c.offset:c.offset + len(c.before)] = c.before
        self.allocations = entry.allocations_before.copy()
        self.recycled_ranges = entry.recycled_before.copy()
        self._snapshot = None
        self.future.append(entry)
        return entry.label

    def redo(self):
        if self._pending is not None:
            raise RomError("Cannot redo an open transaction")
        if not self.future:
            raise RomError("Nothing to redo")
        entry = self.future.pop()
        applied = []
        for c in entry.changes:
            if self.read(c.offset, len(c.before)) != c.before:
                for done in reversed(applied):
                    self._data[done.offset:done.offset + len(done.before)] = done.before
                self._snapshot = None
                self.future.append(entry)
                raise RomError("Redo base data differs")
            self._data[c.offset:c.offset + len(c.after)] = c.after
            applied.append(c)
        self._snapshot = None
        self.allocations = entry.allocations_after.copy()
        self.recycled_ranges = entry.recycled_after.copy()
        self.history.append(entry)
        return entry.label

    def pointer(self, offset):
        value = struct.unpack("<I", self.read(offset, 4))[0]
        if value >> 25 == 6:
            from .compressed_static_icons import icon_pointer
            from .resources import ResourceError
            try:
                return icon_pointer(self, offset, value)
            except ResourceError as error:
                raise RomError(str(error)) from error
        if not GBA_BASE <= value < GBA_BASE + len(self._data):
            raise RomError(f"Invalid ROM pointer 0x{value:08X} at 0x{offset:X}")
        return value - GBA_BASE

    def write_pointer(self, at, target, label="Update pointer"):
        self._bounds(target, 1)
        self.write(at, struct.pack("<I", target + GBA_BASE), label)

    def header_info(self):
        return {
            "title": self.read(0xA0, 12).rstrip(b"\0").decode("ascii", "replace"),
            "game_code": self.read(0xAC, 4).decode("ascii", "replace"),
            "size": len(self._data), "sha256": self.sha256,
            "header_checksum": self._data[0xBD],
            "computed_header_checksum": (-sum(self._data[0xA0:0xBD]) - 0x19) & 255,
        }

    def validate(self):
        issues = []
        header = self.header_info()
        if header["header_checksum"] != header["computed_header_checksum"]:
            issues.append({"severity": "warning", "message": "GBA header checksum mismatch (also check the untouched source); header is preserved"})
        for index, (a, b) in enumerate(self.recycled_ranges):
            try:
                self._bounds(a, b - a)
                if (a == b or not self._writable(a, b, allocations=[], recycled=[])
                        or any(a < y and x < b for x, y, _ in self.free_ranges)
                        or any(a < y and x < b for x, y in self.recycled_ranges[:index])):
                    raise RomError("Invalid retired range")
            except (RomError, TypeError):
                issues.append({"severity": "error", "message": "Recycled space is outside verified owned regions or overlaps another pool"})
            else:
                contents = bytearray(self.read(a, b - a))
                for start, end in self.allocations:
                    left, right = max(a, start), min(b, end)
                    if left < right:
                        contents[left - a:right - a] = b"\xff" * (right - left)
                if contents.count(255) != len(contents):
                    issues.append({"severity": "error", "message": "Unallocated recycled space contains data instead of FF"})
        spans = sorted(self._active_regions() + [(a, b, "allocation") for a, b in self.allocations])
        for first, second in zip(spans, spans[1:]):
            if first[1] > second[0]:
                issues.append({"severity": "error", "message": f"Address overlap: {first[2]} / {second[2]}"})
        for entry in self.history:
            # A relocation transaction clears the superseded copy before it
            # drops that allocation, so its writes are authorized by the union
            # of the before/after allocation sets.
            allowed = sorted(set(entry.allocations_before) | set(entry.allocations_after))
            for c in entry.changes:
                if (c.offset, c.after) in entry.verified_writes:
                    continue
                if not self._writable(c.offset, c.offset + len(c.after),
                                      allocations=allowed if c.allocations is None else c.allocations,
                                      recycled=entry.recycled_before if c.recycled is None else c.recycled) and not (
                        c.after == b"\xff" * len(c.after)
                        and self._writable(c.offset, c.offset + len(c.after), allocations=[], recycled=[])):
                    issues.append({"severity": "error", "message": f"Unauthorized journal write at 0x{c.offset:X}"})
        return issues
