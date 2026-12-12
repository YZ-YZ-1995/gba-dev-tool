"""Fingerprint-adapter-owned UE55 ability and item catalogs; no executable edits."""

import struct

from .adapters import MOVE_DESCRIPTION_OFFSET, _number, decode_text, encode_text
from .rom import GBA_BASE, RomError


ABILITY_NAMES_OFFSET = 0x1D03068
ABILITY_DESCRIPTIONS_OFFSET = 0x1D00218
ABILITY_COUNT = 342
ITEM_OFFSET = 0xFC2C7C
ITEM_COUNT = 800
ITEM_STRIDE = 44
ITEM_FIELDS = {"price": (16, 65535, "H"), "hold_effect": (18, 255, "B"),
               "hold_param": (19, 255, "B"), "pocket": (26, 5, "B"),
               "item_type": (27, 255, "B")}


class CatalogManager:
    tables = {
        "abilities": {"offset": ABILITY_NAMES_OFFSET, "count": ABILITY_COUNT, "stride": 13,
                      "fields": ["name", "description"]},
        "items": {"offset": ITEM_OFFSET, "count": ITEM_COUNT, "stride": ITEM_STRIDE,
                  "fields": ["name", "description", *ITEM_FIELDS]},
    }

    def __init__(self, rom, adapter):
        if adapter.rom is not rom or adapter.id != "ultimate-emerald-55":
            raise RomError("Catalogs require the fingerprint-verified UE55 adapter")
        self.rom, self.adapter = rom, adapter
        self.tables = {name: {**descriptor, "fields": descriptor["fields"].copy()} for name, descriptor in type(self).tables.items()}
        self._source_text = {}
        for table, descriptor in self.tables.items():
            self._authorize([(descriptor["offset"], descriptor["offset"] + descriptor["count"] * descriptor["stride"])], f"UE55 {table}")
        self._authorize([(ABILITY_DESCRIPTIONS_OFFSET, ABILITY_DESCRIPTIONS_OFFSET + ABILITY_COUNT * 4)], "UE55 ability description pointers")
        for table, descriptor in self.tables.items():
            for index in range(descriptor["count"]):
                pointer_at = self._description_at(table, index, source=True)
                value = struct.unpack_from("<I", rom.source, pointer_at)[0]
                start = value - GBA_BASE
                # UE55 deliberately stores 0x00114514 for 71 ability descriptions; item 377 has a null pointer.
                self._source_text[(table, index)] = self._text(start, source=True)[1] if 0 <= start < len(rom.source) else None
        self._authorize([span for span in self._source_text.values() if span], "UE55 verified catalog descriptions")
        adapter._catalog_text_pointers = self.description_pointers
        self._source_records = {table: self.records(table) for table in self.tables}
        self._source_text[("abilities", ABILITY_COUNT)] = None
        self._source_records["abilities"].append({"id": ABILITY_COUNT, "name": "", "description": ""})
        self._prepare_item_slot()

    def _ability_offset(self, key, source=False):
        original = ABILITY_NAMES_OFFSET if key == "names" else ABILITY_DESCRIPTIONS_OFFSET
        layout = getattr(self.adapter, "ability_offset", None)
        return original if source or not callable(layout) else layout(key)

    def _item_offset(self, source=False):
        manager = getattr(self.adapter, "item_addition", None)
        return ITEM_OFFSET if source or manager is None else manager.offset

    def _new_index(self, table):
        return ABILITY_COUNT if table == "abilities" else ITEM_COUNT

    def _ensure_source_records(self, table, count):
        """Lazily extend cached source records for IDs created by capacity growth."""
        if not hasattr(self, "_source_records"):
            return self._new_index(table)
        records = self._source_records[table]
        first = self._new_index(table)
        while len(records) < count:
            index = len(records)
            self._source_text.setdefault((table, index), None)
            if table == "abilities":
                records.append({"id": index, "name": "", "description": ""})
            else:
                records.append({"id": index, "name": "", "description": "",
                                **{field: struct.unpack_from("<" + fmt, self.rom.source,
                                                             ITEM_OFFSET + 181 * ITEM_STRIDE + pos)[0]
                                   for field, (pos, _, fmt) in ITEM_FIELDS.items()}})
        return first

    def refresh_capacity(self):
        """Re-sync every catalog count after a capacity transaction."""
        self._sync_item_slot()
        self._sync_abilities()

    def _sync_abilities(self):
        count = getattr(self.adapter, "ability_count", ABILITY_COUNT)
        from .capacity import MAX_NEW_IDS, new_id_count
        if (type(count) is not int
                or not ABILITY_COUNT <= count <= ABILITY_COUNT + MAX_NEW_IDS["abilities"]
                or (count > ABILITY_COUNT + 1
                    and count != ABILITY_COUNT + new_id_count(self.rom, "abilities"))):
            raise RomError("Ability count has no verified catalog layout")
        if count > ABILITY_COUNT and not callable(getattr(self.adapter, "ability_offset", None)):
            raise RomError("Added ability requires the verified relocated catalog layout")
        self._ensure_source_records("abilities", count)
        self.tables["abilities"].update(offset=self._ability_offset("names"), count=count)

    def _prepare_item_slot(self):
        at = ITEM_OFFSET + ITEM_COUNT * ITEM_STRIDE
        start = struct.unpack_from("<I", self.rom.source, at + 20)[0] - GBA_BASE
        self._source_text[("items", ITEM_COUNT)] = self._text(start, source=True)[1] if 0 <= start < len(self.rom.source) else None
        source = self.rom.source
        self._source_records["items"].append({"id": ITEM_COUNT, "name": decode_text(source[at:at + 14]),
                                             "description": self._text(start, source=True)[0] if self._source_text[("items", ITEM_COUNT)] else "",
                                             **{field: struct.unpack_from("<" + fmt, source, at + pos)[0]
                                                for field, (pos, _, fmt) in ITEM_FIELDS.items()}})

    def _item_slot_count(self):
        """Count consecutive verified item IDs from the reserved native bank."""
        manager = getattr(self.adapter, "item_addition", None)
        if manager is not None:
            return manager.new_id_count
        count = 0
        while count <= 64:
            ident = ITEM_COUNT + count
            at = ITEM_OFFSET + ident * ITEM_STRIDE
            if struct.unpack("<H", self.rom.read(at + 14, 2))[0] != ident:
                break
            count += 1
        return count

    def activate_item_slot(self, index=ITEM_COUNT):
        """Expose verified item slots after the addition manager initializes them."""
        count = self._item_slot_count()
        if not ITEM_COUNT <= index < ITEM_COUNT + max(count, 1):
            raise RomError("Only initialized item expansion slots can be activated")
        if count == 0:
            raise RomError("Item slot 800 must be initialized by the verified addition manager")
        self._ensure_source_records("items", ITEM_COUNT + count)
        for offset in range(count):
            at = self._item_offset() + (ITEM_COUNT + offset) * ITEM_STRIDE
            if not self.rom._writable(at, at + ITEM_STRIDE):
                self._authorize([(at, at + ITEM_STRIDE)], f"UE55 verified item slot {ITEM_COUNT + offset}")
        self.tables["items"].update(offset=self._item_offset(), count=ITEM_COUNT + count)
        span = self._source_text.get(("items", ITEM_COUNT))
        if span:
            self._authorize([span], "UE55 verified catalog descriptions")

    def _sync_item_slot(self):
        if not hasattr(self, "_source_records"):
            return
        count = self._item_slot_count()
        self._ensure_source_records("items", ITEM_COUNT + count)
        self.tables["items"].update(offset=self._item_offset(), count=ITEM_COUNT + count)
        if count == 0:
            at = self._item_offset() + ITEM_COUNT * ITEM_STRIDE
            if struct.unpack("<H", self.rom.read(at + 14, 2))[0] != 0:
                raise RomError("Unverified item identity in the reserved expansion slot")
        elif self.tables["items"]["count"] != ITEM_COUNT + count:
            self.activate_item_slot()

    def _authorize(self, spans, label):
        """Register only uncovered portions; descriptions can share existing adapter text."""
        merged = []
        for start, end in sorted(set(spans)):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        for start, end in merged:
            cursor = start
            for a, b, _ in sorted(self.rom.regions):
                if b <= cursor:
                    continue
                if a >= end:
                    break
                if a > cursor:
                    self.rom.authorize(cursor, min(a, end), label)
                cursor = max(cursor, b)
            if cursor < end:
                self.rom.authorize(cursor, end, label)

    def _table(self, table, index):
        if table == "items":
            self._sync_item_slot()
        elif table == "abilities":
            self._sync_abilities()
        if table not in self.tables:
            raise RomError(f"Unknown catalog: {table}")
        descriptor = self.tables[table]
        _number(index, descriptor["count"] - 1, "record id")
        return descriptor, descriptor["offset"] + index * descriptor["stride"]

    def _description_at(self, table, index, source=False):
        return self._ability_offset("descriptions", source=source) + index * 4 if table == "abilities" else self._item_offset(source=source) + index * ITEM_STRIDE + 20

    def _text(self, start, source=False):
        data = self.rom.source if source else self.rom.data
        if not 0 <= start < len(data):
            raise RomError("Invalid catalog description pointer")
        end = data.find(b"\xff", start, min(start + 4096, len(data)))
        if end < 0:
            raise RomError("Catalog description has no terminator within 4096 bytes")
        return decode_text(data[start:end]), (start, end + 1)

    def _description(self, table, index):
        pointer_at = self._description_at(table, index)
        value = struct.unpack("<I", self.rom.read(pointer_at, 4))[0]
        baseline = (None if (table == "abilities" and index >= ABILITY_COUNT
                             or table == "items" and index >= ITEM_COUNT + 58) else
                    struct.unpack_from("<I", self.rom.source, self._description_at(table, index, source=True))[0])
        if self._source_text[(table, index)] is None and value == baseline:
            return "", None
        text, span = self._text(value - GBA_BASE)
        if not any(a == span[0] and span[1] <= b for a, b in [s for s in self._source_text.values() if s] + self.rom.allocations):
            raise RomError("Catalog text pointer or payload exceeds its verified source/allocation range")
        return text, span

    def description_pointers(self):
        """Valid current pointers for cross-catalog copy-on-write; skip unchanged native placeholders."""
        self._sync_item_slot()
        self._sync_abilities()
        for table, descriptor in self.tables.items():
            for index in range(descriptor["count"]):
                if self._description(table, index)[1] is not None:
                    yield self._description_at(table, index)

    def records(self, table):
        if table == "items":
            self._sync_item_slot()
        elif table == "abilities":
            self._sync_abilities()
        if table not in self.tables:
            raise RomError(f"Unknown catalog: {table}")
        return [self.get_record(table, index) for index in range(self.tables[table]["count"])]

    def record_index(self, table):
        descriptor, offset = self._table(table, 0)
        stride, count = descriptor["stride"], descriptor["count"]
        name_size = 13 if table == "abilities" else 14
        data = self.rom.read(offset, count * stride)
        fields = {key: ITEM_FIELDS[key][0] for key in ("pocket", "hold_effect", "hold_param", "item_type")} if table == "items" else {}
        return [{"id": index, "name": decode_text(data[index * stride:index * stride + name_size]),
                 **{key: data[index * stride + pos] for key, pos in fields.items()}}
                for index in range(count)]

    def get_record(self, table, index):
        descriptor, at = self._table(table, index)
        record = {"id": index, "name": decode_text(self.rom.read(at, 13 if table == "abilities" else 14)),
                  "description": self._description(table, index)[0]}
        if table == "items":
            record.update({field: struct.unpack("<" + fmt, self.rom.read(at + pos, struct.calcsize(fmt)))[0]
                           for field, (pos, _, fmt) in ITEM_FIELDS.items()})
        return record

    def _validate_fields(self, table, fields, index=None):
        if "name" in fields:
            encode_text(fields["name"], 13 if table == "abilities" else 14)
            baseline = ABILITY_COUNT if table == "abilities" else ITEM_COUNT
            if index is not None and index >= baseline and not fields["name"].strip():
                raise RomError("A new catalog entry requires a nonempty name")
        if "description" in fields and len(encode_text(fields["description"])) > 4096:
            raise RomError("Catalog descriptions support at most 4096 encoded bytes")
        if table == "items":
            for field, (_, maximum, _) in ITEM_FIELDS.items():
                if field in fields:
                    _number(fields[field], maximum, field)
            if index is not None and index >= ITEM_COUNT:
                template = ITEM_OFFSET + 181 * ITEM_STRIDE
                for field in ("hold_effect", "pocket", "item_type"):
                    if field == "hold_effect" and fields.get(field) == 0:
                        continue
                    if field == "hold_effect" and fields.get(field) == 80:
                        from .fairy_feather import recognized
                        if recognized(self.rom, index):
                            continue
                    if field == "hold_effect" and fields.get(field) == 220:
                        from .covert_cloak import recognized
                        if recognized(self.rom, index):
                            continue
                    if field == "hold_effect" and fields.get(field) == 221:
                        from .clear_amulet import recognized
                        if recognized(self.rom, index):
                            continue
                    if field == "hold_effect" and fields.get(field) == 222:
                        from .loaded_dice import recognized
                        if recognized(self.rom, index):
                            continue
                    if field == "hold_effect" and fields.get(field) == 223:
                        from .punching_glove import ITEM, approved_references
                        if index == ITEM and approved_references(self.rom):
                            continue
                    if field == "hold_effect" and fields.get(field) == 224:
                        from .ability_shield import recognized
                        if recognized(self.rom, index):
                            continue
                    if field == "hold_effect" and fields.get(field) in (139, 225, 226, 253):
                        from .item_addition import approved_new_hold_effect
                        if approved_new_hold_effect(self.rom, index, fields[field]):
                            continue
                    if field == "item_type" and fields.get(field) == 1:
                        from .evolution_items import is_evolution_item
                        from .mochi import recognized as is_mochi
                        from .native_terastal_items import recognized as is_tera_item
                        if (is_evolution_item(self.rom, self.adapter, index) or is_mochi(self.rom, index)
                                or is_tera_item(self.rom, index) is not None):
                            continue
                    if field == 'pocket' and fields.get(field) == 5:
                        from .native_terastal_items import is_key_orb
                        if is_key_orb(self.rom, index):
                            continue
                    if field in fields and fields[field] != self.rom.source[template + ITEM_FIELDS[field][0]]:
                        raise RomError("New items must retain template 181 pocket and type and a verified hold effect")

    def update_record(self, table, index, fields):
        descriptor, at = self._table(table, index)
        if not isinstance(fields, dict):
            raise RomError("Record fields must be an object")
        fields = dict(fields)
        if "id" in fields and fields.pop("id") != index:
            raise RomError("A record's id cannot be changed")
        unknown = set(fields) - set(descriptor["fields"])
        if unknown:
            raise RomError(f"Unknown or read-only fields: {', '.join(sorted(unknown))}")
        self._validate_fields(table, fields, index)
        current = self.get_record(table, index)
        if index == 0:
            if any(value != current[key] for key, value in fields.items()):
                raise RomError("Catalog zero is an engine-reserved sentinel")
            return
        with self.rom.transaction(f"Edit {table} {index}"):
            if "name" in fields and fields["name"] != current["name"]:
                self.rom.write(at, encode_text(fields["name"], 13 if table == "abilities" else 14))
            if table == "items":
                for field, (pos, _, fmt) in ITEM_FIELDS.items():
                    if field in fields:
                        self.rom.write(at + pos, struct.pack("<" + fmt, fields[field]))
            if "description" in fields and fields["description"] != current["description"]:
                self._update_description(table, index, fields["description"])

    def _update_description(self, table, index, value):
        _, old = self._description(table, index)
        payload = encode_text(value)
        pointer_at = self._description_at(table, index)
        pointers = list(self.description_pointers())
        # Reuse only complete, currently referenced, editor-owned strings.
        # Native source strings are excluded: appended-item validation permits
        # its template text or a registered allocation, not an arbitrary source
        # address. Re-read live pointers/bytes every time so undo, rollback and
        # saved-journal replay cannot leave a stale interning cache.
        allocations = dict(self.rom.allocations)
        for other_at in pointers:
            start = self.rom.pointer(other_at)
            if (start in allocations and start + len(payload) <= allocations[start]
                    and self.rom.read(start, len(payload)) == payload):
                self.rom.write_pointer(pointer_at, start)
                return
        if hasattr(self.adapter, "_sync_layout"):
            self.adapter._sync_layout()
        dex = getattr(self.adapter, "tables", {}).get("dex", {"offset": 0x1250000, "stride": 32, "count": 906})
        pointers.extend(dex["offset"] + other * dex["stride"] + 16 for other in range(dex["count"]))
        move_offset = getattr(self.adapter, "move_offset", None)
        descriptions = move_offset("descriptions") if callable(move_offset) else MOVE_DESCRIPTION_OFFSET
        pointers.extend(descriptions + other * 4 for other in range(getattr(self.adapter, "move_count", 938) - 1))
        shared = False
        if old:
            for other_at in pointers:
                if other_at == pointer_at:
                    continue
                start = self.rom.pointer(other_at)
                end = self._text(start)[1][1]
                if start < old[1] and old[0] < end:
                    shared = True
                    break
        if old and len(payload) <= old[1] - old[0] and not shared:
            self.rom.write(old[0], payload)
        else:
            new = self.rom.allocate(len(payload), alignment=4)
            self.rom.write(new, payload)
            self.rom.write_pointer(pointer_at, new)

    def validate(self):
        from .native_next102_items import is_retired_row
        from .native_prism_scale import ITEM as PRISM_SCALE, owns_item as owns_prism_scale

        issues = []
        try:
            self._sync_item_slot()
            self._sync_abilities()
        except ValueError as exc:
            return [{"severity": "error", "message": f"catalog layout: {exc}"}]
        for table, descriptor in self.tables.items():
            for index in range(descriptor["count"]):
                try:
                    _, at = self._table(table, index)
                    record = self.get_record(table, index)
                    changed = {key: value for key, value in record.items() if key != "id" and value != self._source_records[table][index][key]}
                    size = 13 if table == "abilities" else 14
                    name = self.rom.read(at, size)
                    is_new = index >= (ABILITY_COUNT if table == "abilities" else ITEM_COUNT)
                    source_at = ABILITY_NAMES_OFFSET + index * 13 if table == "abilities" else ITEM_OFFSET + index * ITEM_STRIDE
                    source_name = None if is_new else self.rom.source[source_at:source_at + size]
                    if name != source_name and b"\xff" not in name:
                        raise RomError("Catalog name lacks its terminator")
                    if is_new:
                        self._validate_fields(table, {"name": record["name"]}, index)
                    self._validate_fields(table, changed, index)
                    source_pointer_at = self._description_at(table, index, source=True)
                    if index == 0 and (changed or self.rom.read(at, descriptor["stride"]) != self.rom.source[source_at:source_at + descriptor["stride"]]
                                       or self.rom.read(self._description_at(table, index), 4) != self.rom.source[source_pointer_at:source_pointer_at + 4]):
                        raise RomError("Engine-reserved catalog sentinel was changed")
                    if table == "items":
                        if is_retired_row(self.rom, index, at):
                            continue
                        template = ITEM_OFFSET + 181 * ITEM_STRIDE if is_new else source_at
                        if is_new and self.rom.read(at + 14, 2) != struct.pack("<H", index):
                            raise RomError(f"Expanded item identity must remain {index}")
                        for pos, size in ([(24, 2), (28, 16)] if is_new else [(14, 2), (24, 2), (28, 16)]):
                            expected = self.rom.source[template + pos:template + pos + size]
                            if is_new and pos == 24:
                                from .native_terastal_items import KEY_IMPORTANCE, is_key_orb
                                if is_key_orb(self.rom, index):
                                    expected = bytes((KEY_IMPORTANCE, 0))
                            if is_new and pos == 28:
                                from .evolution_items import STONE_CALLBACK, is_evolution_item
                                if is_evolution_item(self.rom, self.adapter, index):
                                    expected = struct.pack('<I', STONE_CALLBACK) + expected[4:]
                                from .mochi import CALLBACK as MOCHI_CALLBACK, recognized as is_mochi
                                if is_mochi(self.rom, index):
                                    expected = struct.pack('<I', MOCHI_CALLBACK) + expected[4:]
                                from .native_terastal_items import recognized as tera_recognized
                                if (tera_callback := tera_recognized(self.rom, index)) is not None:
                                    expected = struct.pack('<I', tera_callback) + expected[4:]
                            if pos == 28 and index == PRISM_SCALE and owns_prism_scale(self.rom):
                                from .evolution_items import STONE_CALLBACK
                                expected = struct.pack('<I', STONE_CALLBACK) + expected[4:]
                            if pos == 28 and record['hold_effect'] == 139:
                                from .item_addition import approved_mega_target
                                mega_target = approved_mega_target(self.rom, index)
                                if mega_target is not None:
                                    expected = expected[:12] + struct.pack('<I', mega_target)
                            if self.rom.read(at + pos, size) != expected:
                                raise RomError("Read-only item identity, callback or undocumented bytes were changed")
                except (ValueError, struct.error) as exc:
                    issues.append({"severity": "error", "message": f"{table}[{index}]: {exc}"})
        return issues
