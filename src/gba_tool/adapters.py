"""Fingerprint-locked Ultimate Emerald 5.5 tables.

Layout provenance: g0dw5/gen3-save-editor, crates/gen3-core/src/{ultimate,rom}.rs.
Only documented fields are written; unused struct bytes are preserved.
"""

from functools import lru_cache
from pathlib import Path
import hashlib
import re
import struct
from types import SimpleNamespace

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256 as ULTIMATE_SHA256, fingerprint_diagnosis
# Native LDR literals at 0x703F0 / 0x70468 point here; upstream's 0x1D78128 is mid-list.
EGG_OFFSET, EGG_WORDS = 0x1D780CC, 3036
# Native CMP r2,#15 at 0x70446 bounds the inheritance buffer.
EGG_MOVE_LIMIT = 16
# Native move-1 indexing at 0x1C3ED2 / 0x1D2A96; only existing moves 1..937.
MOVE_DESCRIPTION_OFFSET = 0x1D2AD00
SPECIES_OFFSETS = {"species": 0xF186E0, "species_names": 0xF2B790, "species_abilities": 0x17A0000,
                   "evolutions": 0xF387C0, "level_up": 0x1D89518, "tm": 0xFCD8F4, "tutor": 0x1750000,
                   "front": 0xF20A20, "back": 0xF22FA0, "normal": 0xF25520, "shiny": 0xF27AA0,
                   "icon": 0xF2A020, "icon_palette": 0xF2B2E0}
SPECIES_ARRAYS = [("stats", 0, 6, 255), ("types", 6, 2, 23), ("egg_groups", 20, 2, 15)]
SPECIES_SCALARS = [("catch_rate", 8, 255), ("exp_yield", 9, 255), ("gender_ratio", 16, 255), ("egg_cycles", 17, 255), ("friendship", 18, 255), ("growth", 19, 5)]
MOVE_SCALARS = [("effect", 0, 255), ("power", 1, 255), ("type", 2, 23), ("accuracy", 3, 100), ("pp", 4, 255), ("chance", 5, 100), ("target", 6, 255), ("flags", 8, 255), ("category", 10, 2)]


@lru_cache(maxsize=1)
def _charmap():
    decode = {}
    for line in Path(__file__).with_name("data").joinpath("charmap.txt").read_text(encoding="utf-8-sig").splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        decode[bytes.fromhex(key)] = value or " "
    encode = {value: key for key, value in decode.items() if key != b"\xff"}
    encode["\n"] = b"\xfe"
    return decode, encode


def decode_text(raw):
    """Decode the game's Chinese/Latin charmap, preserving unknown bytes as tokens."""
    raw = bytes(raw)
    mapping, _ = _charmap()
    result, at = [], 0
    while at < len(raw) and raw[at] != 255:
        for size in (5, 2, 1):
            key = raw[at:at + size]
            if len(key) == size and key in mapping:
                result.append(mapping[key])
                at += size
                break
        else:
            result.append(f"{{0x{raw[at]:02X}}}")
            at += 1
    return "".join(result)


def encode_text(value, length=None):
    """Encode names without truncating a multibyte Chinese glyph."""
    if not isinstance(value, str):
        raise RomError("Text must be a string")
    _, mapping = _charmap()
    result, at = bytearray(), 0
    tokens = sorted((s for s in mapping if len(s) > 1), key=len, reverse=True)
    while at < len(value):
        raw = re.match(r"\{0x([0-9A-Fa-f]{2})\}", value[at:])
        if raw:
            byte = int(raw[1], 16)
            if byte == 255:
                raise RomError("An embedded string terminator is not allowed")
            result.append(byte)
            at += len(raw[0])
            continue
        token = next((s for s in tokens if value.startswith(s, at)), value[at])
        if token not in mapping:
            raise RomError(f"Character {token!r} is absent from the verified game charmap")
        result.extend(mapping[token])
        at += len(token)
    result.append(255)
    if length is not None:
        if len(result) > length:
            raise RomError(f"Encoded text needs {len(result)} bytes; slot capacity is {length}")
        result.extend(bytes(length - len(result)))
    return bytes(result)


def _number(value, maximum, field, minimum=0):
    if type(value) is not int or not minimum <= value <= maximum:
        raise RomError(f"{field} must be an integer in {minimum}..{maximum}")
    return value


def _array(value, count, maximum, field):
    if not isinstance(value, list) or len(value) != count:
        raise RomError(f"{field} requires a list of {count} values")
    return [_number(v, maximum, field) for v in value]


class UltimateEmerald55Adapter:
    id = "ultimate-emerald-55"
    name = "究极绿宝石 5.5 · 失落之古遗"
    @property
    def species_count(self):
        from .capacity import new_id_count
        manager = getattr(self, "species_addition", None)
        return 1200 + new_id_count(self.rom, "species") if manager and manager.active else 1200

    @property
    def move_count(self):
        from .capacity import new_id_count
        manager = getattr(self, "move_addition", None)
        return 938 + new_id_count(self.rom, "moves") if manager and manager.active else 938

    @property
    def ability_count(self):
        from .capacity import new_id_count
        manager = getattr(self, "ability_addition", None)
        return 342 + new_id_count(self.rom, "abilities") if manager and manager.active else 342

    def ability_offset(self, key):
        if getattr(self, "ability_addition", None):
            return self.ability_addition.layout[key]
        return {"names": 0x1D03068, "descriptions": 0x1D00218}[key]

    @property
    def egg_offset(self):
        return self.egg_expansion.offset if getattr(self, "egg_expansion", None) else EGG_OFFSET

    @property
    def egg_word_count(self):
        return self.egg_expansion.word_count if getattr(self, "egg_expansion", None) else EGG_WORDS

    def species_offset(self, key):
        if getattr(self, "species_addition", None):
            return self.species_addition.offset(key)
        return SPECIES_OFFSETS[key]

    def move_offset(self, key):
        if getattr(self, "move_addition", None):
            return self.move_addition.offset(key)
        return {"stats": 0x1D863B9, "names": 0x1D3022C, "descriptions": MOVE_DESCRIPTION_OFFSET}[key]

    def _sync_layout(self):
        from . import native_dex_packed, native_dex_entries
        self.tables["dex"]["stride"] = 28 if native_dex_packed.recognize(self.rom) else 32
        self.tables["dex"]["count"] = 1026 if native_dex_entries.recognize(self.rom) else 906
        species_count, move_count = self.species_count, self.move_count
        for table in ("species", "evolutions", "level_up", "tm", "tutor"):
            self.tables[table].update(offset=self.species_offset(table), count=species_count)
        self.tables["egg"]["count"] = species_count
        self.tables["egg"]["offset"] = self.egg_offset
        self.tables["moves"].update(offset=self.move_offset("stats"), count=move_count)

    def _baseline_record(self, table, index):
        rows = self._source_records[table]
        source_index = index if index < len(rows) else self.move_addition.template_for(index) if table == "moves" else 1
        return rows[source_index]
    # Addresses describe this exact ROM fingerprint, never a standard Emerald fallback.
    tables = {
        "species": {"offset": 0xF186E0, "count": 1200, "stride": 28,
                    "fields": ["name", "stats", "types", "catch_rate", "exp_yield", "ev_yield", "items", "gender_ratio", "egg_cycles", "friendship", "growth", "egg_groups", "abilities"]},
        "moves": {"offset": 0x1D863B9, "count": 938, "stride": 12,
                  "fields": ["name", "effect", "power", "type", "accuracy", "pp", "chance", "target", "priority", "flags", "category", "description"]},
        "evolutions": {"offset": 0xF387C0, "count": 1200, "stride": 40, "fields": ["evolutions"]},
        "level_up": {"offset": 0x1D89518, "count": 1200, "stride": 4, "fields": ["moves"]},
        "egg": {"offset": EGG_OFFSET, "count": 1200, "stride": 0, "fields": ["moves"]},
        "tm": {"offset": 0xFCD8F4, "count": 1200, "stride": 16, "fields": ["compatible"]},
        "tutor": {"offset": 0x1750000, "count": 1200, "stride": 16, "fields": ["compatible"]},
        "tm_moves": {"offset": 0x1E0FE80, "count": 128, "stride": 2, "fields": ["move"]},
        "tutor_moves": {"offset": 0xFD80B8, "count": 127, "stride": 2, "fields": ["move"]},
        "dex": {"offset": 0x1250000, "count": 906, "stride": 32,
                "fields": ["category", "height", "weight", "description"]},
    }

    def __init__(self, rom):
        fingerprint = hashlib.sha256(rom.source).hexdigest()
        if len(rom.source) != 0x2000000 or fingerprint != ULTIMATE_SHA256:
            raise RomError(fingerprint_diagnosis(fingerprint) if len(rom.source) == 0x2000000
                           else "ROM size is not the audited 32 MiB UE55 image")
        self.rom = rom
        self.tables = {name: {**table, "fields": table["fields"].copy()} for name, table in type(self).tables.items()}
        for name, table in self.tables.items():
            if table["stride"]:
                rom.authorize(table["offset"], table["offset"] + table["count"] * table["stride"], f"UE55 {name}")
        for start, size, label in [(0xF2B790, 1200 * 11, "species names"),
                                   (0x17A0000, 1200 * 6, "species abilities"),
                                   (0x1D3022C, 938 * 13, "move names"),
                                   (MOVE_DESCRIPTION_OFFSET, 937 * 4, "move description pointers"),
                                   (0x1F0B760, 80, "Eevee evolution override"),
                                   (EGG_OFFSET, EGG_WORDS * 2, "egg moves")]:
            rom.authorize(start, start + size, f"UE55 {label}")
        self._level_source = {}
        spans = []
        for species in range(1200):
            pointer = struct.unpack_from("<I", rom.source, 0x1D89518 + species * 4)[0]
            if not pointer:
                continue
            offset = pointer - 0x08000000
            entries, end = self._read_levels(offset, source=True)
            self._level_source[species] = (offset, end)
            spans.append((offset, end))
        self._authorize_spans(spans, "UE55 verified level-up payload")
        self._dex_source = {}
        for index in range(906):
            pointer = struct.unpack_from("<I", rom.source, 0x1250000 + index * 32 + 16)[0]
            start = pointer - 0x08000000
            _, end = self._description(start, source=True)
            self._dex_source[index] = (start, end)
        self._authorize_spans(self._dex_source.values(), "UE55 verified dex description")
        self._move_description_source = {}
        for index in range(1, self.move_count):
            pointer = struct.unpack_from("<I", rom.source, MOVE_DESCRIPTION_OFFSET + (index - 1) * 4)[0]
            start = pointer - 0x08000000
            _, end = self._description(start, source=True)
            self._move_description_source[index] = (start, end)
        self._authorize_spans(self._move_description_source.values(), "UE55 verified move description")
        self._egg_source = self._egg_lists()
        self._source_records = {table: self.records(table) for table in self.tables if table != "egg"}
        self._source_records["egg"] = [{"id": i, "moves": self._egg_source.get(i, [])} for i in range(1200)]
        from .catalogs import CatalogManager
        self.catalogs = CatalogManager(rom, self)
        self.tables.update(self.catalogs.tables)

    def _authorize_spans(self, spans, label):
        merged = []
        for start, end in sorted(set(spans)):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        for start, end in merged:
            self.rom.authorize(start, end, label)

    def _description(self, offset, source=False):
        data = self.rom.source if source else self.rom.data
        if not 0 <= offset < len(data):
            raise RomError("Invalid text description pointer")
        raw = bytes(data[offset:min(offset + 4096, len(data))])
        end = raw.find(b"\xff")
        if end < 0:
            raise RomError("Text description has no terminator within 4096 bytes")
        return decode_text(raw[:end]), offset + end + 1

    def species_dex_number(self, species):
        self._table("species", species)
        if not species:
            return 0
        return struct.unpack("<H", self.rom.read(self._national_dex_base() + (species - 1) * 2, 2))[0]

    def _national_dex_base(self):
        from .capacity import MAPPING_TABLES
        forward, reverse = MAPPING_TABLES["national"]["refs"]
        base = self.rom.pointer(forward)
        if self.rom.pointer(reverse) != base:
            raise RomError("National forward and reverse mapping tables disagree")
        return base

    def _table(self, name, index):
        self._sync_layout()
        if name not in self.tables:
            raise RomError(f"Unknown table: {name}")
        table = self.tables[name]
        _number(index, table["count"] - 1, "record id")
        return table, table["offset"] + index * table["stride"]

    def records(self, table):
        self._sync_layout()
        if hasattr(self, "catalogs") and table in self.catalogs.tables:
            return self.catalogs.records(table)
        if table not in self.tables:
            raise RomError(f"Unknown table: {table}")
        return [self.get_record(table, i) for i in range(self.tables[table]["count"])]

    def record_index(self, table):
        """Read browser labels without decoding descriptions or per-species child tables."""
        if table in self.catalogs.tables:
            return self.catalogs.record_index(table)
        self._sync_layout()
        if table not in self.tables:
            raise RomError(f"Unknown table: {table}")
        descriptor = self.tables[table]
        count, stride, offset = (descriptor[key] for key in ("count", "stride", "offset"))
        if table == "species":
            names = self.rom.read(self.species_offset("species_names"), count * 11)
            rows = self.rom.read(offset, count * stride)
            national = self.rom.read(self._national_dex_base(), (count - 1) * 2)
            return [{"id": index, "name": decode_text(names[index * 11:(index + 1) * 11]),
                     "types": list(rows[index * stride + 6:index * stride + 8]),
                     "national_dex": struct.unpack_from("<H", national, (index - 1) * 2)[0] if index else 0}
                    for index in range(count)]
        if table == "moves":
            names = self.rom.read(self.move_offset("names"), count * 13)
            rows = self.rom.read(offset, count * stride)
            fields = (("type", 2), ("category", 10), ("power", 1), ("accuracy", 3), ("pp", 4), ("effect", 0), ("flags", 8))
            return [{"id": index, "name": decode_text(names[index * 13:(index + 1) * 13]),
                     **{name: rows[index * stride + column] for name, column in fields}}
                    for index in range(count)]
        if table in ("tm_moves", "tutor_moves"):
            moves = struct.unpack(f"<{count}H", self.rom.read(offset, count * stride))
            return [{"id": index, "move": move} for index, move in enumerate(moves)]
        return [{"id": index} for index in range(count)]

    def _read_levels(self, offset, source=False):
        data = self.rom.source if source else self.rom.data
        if not 0 <= offset < len(data):
            raise RomError(f"Invalid level-up pointer 0x{offset:X}")
        out = []
        for i in range(128):
            at = offset + i * 3
            if at + 2 > len(data):
                raise RomError("Level-up list crosses the ROM boundary")
            move = struct.unpack_from("<H", data, at)[0]
            if move == 65535:
                return out, at + 2
            if at + 3 > len(data):
                raise RomError("Truncated level-up entry")
            level = data[at + 2]
            if move == 0 and level == 255:
                return out, at + 3
            if not 1 <= move < (938 if source else self.move_count):
                raise RomError(f"Invalid level-up move {move} at 0x{at:X}")
            out.append({"move": move, "level": level})
        raise RomError("Level-up list has no terminator within 128 entries")

    def _egg_lists(self):
        lists, current = {}, None
        segments = [(self.egg_offset, self.egg_word_count)]
        manager = getattr(self, "egg_expansion", None)
        if manager and manager.split_active:
            split = manager.split_layout()
            segments.append((split["table"], split["words"]))
        # Both counts are derived from the ROM and cannot change while this table
        # is parsed, so resolve them once instead of per halfword.
        species_count, move_count = self.species_count, self.move_count
        for offset, count in segments:
            current = None
            for value in struct.unpack(f"<{count}H", self.rom.read(offset, count * 2)):
                if value == 65535:
                    break
                if 20000 < value < 20000 + species_count:
                    current = value - 20000
                    if current in lists:
                        raise RomError("Duplicate egg move species marker")
                    lists[current] = []
                elif current is not None and 0 < value < move_count:
                    lists[current].append(value)
                else:
                    raise RomError(f"Invalid egg move table value: {value}")
            else:
                raise RomError("Egg move table has no terminator")
        return lists

    def _evolution_location(self, index):
        return (0x1F0B760, 10) if index == 133 else (self.species_offset("evolutions") + index * 40, 5)

    def get_record(self, table, index):
        if hasattr(self, "catalogs") and table in self.catalogs.tables:
            return self.catalogs.get_record(table, index)
        descriptor, at = self._table(table, index)
        record = {"id": index}
        if table == "species":
            b = self.rom.read(at, 28)
            record.update(name=decode_text(self.rom.read(self.species_offset("species_names") + index * 11, 11)),
                          stats=list(b[:6]), types=list(b[6:8]), catch_rate=b[8], exp_yield=b[9],
                          ev_yield=struct.unpack_from("<H", b, 10)[0], items=list(struct.unpack_from("<HH", b, 12)),
                          gender_ratio=b[16], egg_cycles=b[17], friendship=b[18], growth=b[19], egg_groups=list(b[20:22]),
                          abilities=list(struct.unpack("<HHH", self.rom.read(self.species_offset("species_abilities") + index * 6, 6))))
        elif table == "moves":
            b = self.rom.read(at, 12)
            record.update(name=decode_text(self.rom.read(self.move_offset("names") + index * 13, 13)),
                          effect=b[0], power=b[1], type=b[2], accuracy=b[3], pp=b[4], chance=b[5],
                          target=b[6], priority=struct.unpack_from("<b", b, 7)[0], flags=b[8], category=b[10],
                          description=self._description(self.rom.pointer(self.move_offset("descriptions") + (index - 1) * 4))[0] if index else "")
        elif table == "evolutions":
            at, slots = self._evolution_location(index)
            keys = ("method", "qualifier", "parameter", "target", "auxiliary")
            record["evolutions"] = [dict(zip(keys, struct.unpack("<BBHHH", self.rom.read(at + i * 8, 8)))) for i in range(slots)]
        elif table == "level_up":
            pointer = struct.unpack("<I", self.rom.read(at, 4))[0]
            record["moves"] = self._read_levels(self.rom.pointer(at))[0] if pointer else []
        elif table == "egg":
            record["moves"] = self._egg_lists().get(index, [])
        elif table in ("tm", "tutor"):
            bits = int.from_bytes(self.rom.read(at, 16), "little")
            count = 128 if table == "tm" else 127
            record["compatible"] = [bool(bits & (1 << i)) for i in range(count)]
        elif table in ("tm_moves", "tutor_moves"):
            record["move"] = struct.unpack("<H", self.rom.read(at, 2))[0]
        elif table == "dex":
            record.update(category=decode_text(self.rom.read(at, 12)),
                          height=struct.unpack("<H", self.rom.read(at + 12, 2))[0],
                          weight=struct.unpack("<H", self.rom.read(at + 14, 2))[0],
                          description=self._description(self.rom.pointer(at + 16))[0])
        return record

    def update_record(self, table, index, fields):
        if table in self.catalogs.tables:
            return self.catalogs.update_record(table, index, fields)
        descriptor, at = self._table(table, index)
        if not isinstance(fields, dict):
            raise RomError("Record fields must be an object")
        fields = dict(fields)
        if "id" in fields and fields.pop("id") != index:
            raise RomError("A record's id cannot be changed")
        unknown = set(fields) - set(descriptor["fields"])
        if unknown:
            raise RomError(f"Unknown or read-only fields: {', '.join(sorted(unknown))}")
        self._validate_fields(table, index, fields)
        if (table in ("species", "evolutions", "level_up", "egg", "tm", "tutor") and index in (0, 412)) or (table == "moves" and index == 0):
            existing = self.get_record(table, index)
            if any(value != existing[key] for key, value in fields.items()):
                raise RomError("This is an engine-reserved sentinel/egg slot and cannot be repurposed")
            return
        with self.rom.transaction(f"Edit {table} {index}"):
            if table in ("species", "moves"):
                self._update_fixed(table, index, at, fields)
            elif table == "evolutions" and "evolutions" in fields:
                at, slots = self._evolution_location(index)
                rows = fields["evolutions"]
                if not isinstance(rows, list) or len(rows) > slots:
                    raise RomError(f"Evolution slot capacity is {slots}")
                payload = bytearray()
                for row in rows:
                    if not isinstance(row, dict) or set(row) != {"method", "qualifier", "parameter", "target", "auxiliary"}:
                        raise RomError("Each evolution requires method, qualifier, parameter, target and auxiliary")
                    values = [_number(row[k], m, k) for k, m in [("method", 255), ("qualifier", 255), ("parameter", 65535), ("target", self.species_count - 1), ("auxiliary", 65535)]]
                    if values[0] not in (*range(35), *range(250, 256)):
                        raise RomError("Evolution method is not documented for this engine")
                    payload.extend(struct.pack("<BBHHH", *values))
                self.rom.write(at, payload + bytes(slots * 8 - len(payload)))
            elif table == "level_up" and "moves" in fields:
                self._update_levels(index, fields["moves"])
            elif table == "egg" and "moves" in fields:
                self._update_eggs(index, fields["moves"])
            elif table in ("tm", "tutor") and "compatible" in fields:
                values = fields["compatible"]
                count = 128 if table == "tm" else 127
                if not isinstance(values, list) or len(values) != count or any(type(v) is not bool for v in values):
                    raise RomError(f"compatible requires {count} booleans")
                bits = int.from_bytes(self.rom.read(at, 16), "little")
                for i, value in enumerate(values):
                    bits = bits | (1 << i) if value else bits & ~(1 << i)
                self.rom.write(at, bits.to_bytes(16, "little"))
            elif table in ("tm_moves", "tutor_moves") and "move" in fields:
                self.rom.write(at, struct.pack("<H", _number(fields["move"], self.move_count - 1, "move", 1)))
            elif table == "dex":
                if "category" in fields and fields["category"] != decode_text(self.rom.read(at, 12)):
                    self.rom.write(at, encode_text(fields["category"], 12))
                for key, pos in [("height", 12), ("weight", 14)]:
                    if key in fields:
                        self.rom.write(at + pos, struct.pack("<H", _number(fields[key], 65535, key)))
                if "description" in fields:
                    self._update_description(index, fields["description"])

    def _update_description(self, index, value, table="dex"):
        if table == "moves":
            self._validate_bytes(table, index)
        at = self.tables["dex"]["offset"] + index * self.tables["dex"]["stride"] + 16 if table == "dex" else self.move_offset("descriptions") + (index - 1) * 4
        old = self.rom.pointer(at)
        current, end = self._description(old)
        if value == current:
            return
        payload = encode_text(value)
        if len(payload) > 4096:
            raise RomError("Text descriptions support at most 4096 encoded bytes")
        shared = False
        pointers = [self.tables["dex"]["offset"] + other * self.tables["dex"]["stride"] + 16
                    for other in range(self.tables["dex"]["count"])]
        pointers.extend(self.move_offset("descriptions") + (other - 1) * 4 for other in range(1, self.move_count))
        pointers.extend(self._catalog_text_pointers())
        for other_at in pointers:
            if other_at == at:
                continue
            start = self.rom.pointer(other_at)
            other_end = self._description(start)[1]
            if start < end and old < other_end:
                shared = True
                break
        if len(payload) <= end - old and not shared:
            self.rom.write(old, payload)
        else:
            new = self.rom.allocate(len(payload), alignment=4)
            self.rom.write(new, payload)
            self.rom.write_pointer(at, new)

    def _update_fixed(self, table, index, at, fields):
        b = bytearray(self.rom.read(at, 28 if table == "species" else 12))
        if "name" in fields:
            name_at, size = (self.species_offset("species_names") + index * 11, 11) if table == "species" else (self.move_offset("names") + index * 13, 13)
            if fields["name"] != decode_text(self.rom.read(name_at, size)):
                self.rom.write(name_at, encode_text(fields["name"], size))
        if table == "species":
            for key, pos, count, maximum in SPECIES_ARRAYS:
                if key in fields:
                    b[pos:pos + count] = bytes(_array(fields[key], count, maximum, key))
            for key, pos, maximum in SPECIES_SCALARS:
                if key in fields:
                    b[pos] = _number(fields[key], maximum, key)
            if "ev_yield" in fields:
                struct.pack_into("<H", b, 10, _number(fields["ev_yield"], 65535, "ev_yield"))
            if "items" in fields:
                struct.pack_into("<HH", b, 12, *_array(fields["items"], 2, self.tables["items"]["count"] - 1, "items"))
            if "abilities" in fields:
                self.rom.write(self.species_offset("species_abilities") + index * 6, struct.pack("<HHH", *_array(fields["abilities"], 3, self.tables["abilities"]["count"] - 1, "abilities")))
        else:
            for key, pos, maximum in MOVE_SCALARS:
                if key in fields:
                    b[pos] = _number(fields[key], maximum, key)
            if "priority" in fields:
                struct.pack_into("<b", b, 7, _number(fields["priority"], 127, "priority", -128))
        self.rom.write(at, b)
        if table == "moves" and "description" in fields:
            self._update_description(index, fields["description"], table)

    def _update_levels(self, index, rows):
        if not isinstance(rows, list) or len(rows) > 127:
            raise RomError("A level-up list supports at most 127 entries")
        payload = bytearray()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"move", "level"}:
                raise RomError("Level-up entries require move and level")
            payload.extend(struct.pack("<HB", _number(row["move"], self.move_count - 1, "move", 1), _number(row["level"], 100, "level")))
        payload.extend(b"\x00\x00\xff")
        at = self.species_offset("level_up") + index * 4
        pointer = struct.unpack("<I", self.rom.read(at, 4))[0]
        if not pointer and not rows:
            return
        old = self.rom.pointer(at) if pointer else None
        if old is not None and self._read_levels(old)[0] == rows:
            return
        end = self._read_levels(old)[1] if old is not None else 0
        # Shared/suffix-shared payloads require copy-on-write to protect other species.
        shared = False
        if old is not None:
            for other in range(self.species_count):
                if other == index:
                    continue
                p = struct.unpack("<I", self.rom.read(self.species_offset("level_up") + other * 4, 4))[0]
                if p:
                    start = p - 0x08000000
                    other_end = self._read_levels(start)[1]
                    if start < end and old < other_end:
                        shared = True
                        break
        if old is not None and len(payload) <= end - old and not shared:
            self.rom.write(old, payload)
        else:
            new = self.rom.allocate(len(payload), alignment=4)
            self.rom.write(new, payload)
            self.rom.write_pointer(at, new)

    def _update_eggs(self, index, moves):
        if index == 0:
            if moves:
                raise RomError("Species 0 is a reserved sentinel")
            return
        if not isinstance(moves, list):
            raise RomError("Egg moves must be a list")
        moves = [_number(v, self.move_count - 1, "move", 1) for v in moves]
        lists = self._egg_lists()
        if lists.get(index, []) == moves:
            return
        if len(moves) > EGG_MOVE_LIMIT:
            raise RomError(f"The native egg move buffer supports at most {EGG_MOVE_LIMIT} moves per species")
        if moves:
            lists[index] = moves
        else:
            lists.pop(index, None)
        manager = getattr(self, "egg_expansion", None)
        if manager and manager.split_active:
            split = manager.split_layout()
            new = index >= 1200
            segment = {species: values for species, values in lists.items() if (species >= 1200) == new}
            words = [word for species in sorted(segment) for word in [20000 + species, *segment[species]]]
            words.append(65535)
            offset, count = (split["table"], split["words"]) if new else (self.egg_offset, self.egg_word_count)
            if len(words) > count:
                raise RomError("Split egg table segment capacity exceeded")
            self.rom.write(offset, struct.pack(f"<{len(words)}H", *words) + b"\xff\xff" * (count - len(words)))
            return
        words = []
        for species in sorted(lists):
            words.extend([20000 + species, *lists[species]])
        words.append(65535)
        capacity = self.egg_expansion.capacity if getattr(self, "egg_expansion", None) else EGG_WORDS
        payload = struct.pack(f"<{len(words)}H", *words)
        if len(words) > capacity:
            if not getattr(self, "egg_expansion", None):
                raise RomError("Egg table capacity exceeded; no verified expansion manager is available")
            self.egg_expansion.relocate(payload)
        else:
            self.rom.write(self.egg_offset, payload + b"\xff\xff" * (self.egg_word_count - len(words)))

    def clone_species(self, source_id, target_id):
        self._table("species", source_id)
        self._table("species", target_id)
        raise RomError("Complete species cloning is unavailable: icon, cry, animation, dex and engine species-count references are not fully verified; existing IDs are not safe new-species slots")

    def _validate_fields(self, table, index, fields):
        """Shared pure validation for editor updates and decoded patch contents."""
        baseline = self._baseline_record(table, index)
        if (table in ("species", "evolutions", "level_up", "egg", "tm", "tutor") and index in (0, 412)) or (table == "moves" and index == 0):
            if any(value != baseline[key] for key, value in fields.items()):
                raise RomError("Engine-reserved sentinel/egg slot was changed")
        if table in ("species", "moves"):
            if "name" in fields:
                encode_text(fields["name"], 11 if table == "species" else 13)
            for key, _, maximum in SPECIES_SCALARS if table == "species" else MOVE_SCALARS:
                if key in fields:
                    _number(fields[key], maximum, key)
        if table == "species":
            for key, _, count, maximum in SPECIES_ARRAYS:
                if key in fields:
                    _array(fields[key], count, maximum, key)
            self.catalogs._sync_item_slot()
            self.catalogs._sync_abilities()
            for key, count, maximum in [("items", 2, self.tables["items"]["count"] - 1), ("abilities", 3, self.tables["abilities"]["count"] - 1)]:
                if key in fields:
                    _array(fields[key], count, maximum, key)
            if "ev_yield" in fields:
                _number(fields["ev_yield"], 65535, "ev_yield")
        elif table == "moves":
            if index == 938 and getattr(self, "move_addition", None):
                self.move_addition.validate_fields(fields)
            if "priority" in fields:
                _number(fields["priority"], 127, "priority", -128)
            if "description" in fields and len(encode_text(fields["description"])) > 4096:
                raise RomError("Move description exceeds 4096 encoded bytes")
        elif table == "evolutions" and "evolutions" in fields:
            rows = fields["evolutions"]
            if not isinstance(rows, list) or len(rows) > self._evolution_location(index)[1]:
                raise RomError("Evolution slot capacity exceeded")
            for position, row in enumerate(rows):
                if not isinstance(row, dict) or set(row) != {"method", "qualifier", "parameter", "target", "auxiliary"}:
                    raise RomError("Malformed evolution entry")
                for key, maximum in [("method", 255), ("qualifier", 255), ("parameter", 65535), ("target", self.species_count - 1), ("auxiliary", 65535)]:
                    _number(row[key], maximum, key)
                if row["method"] not in (*range(35), *range(250, 256)):
                    raise RomError("Evolution method is not documented for this engine")
                if row["method"] == 7 and (position >= len(baseline["evolutions"]) or row != baseline["evolutions"][position]):
                    self.catalogs._sync_item_slot()
                    _number(row["parameter"], self.tables["items"]["count"] - 1, "evolution item", 1)
        elif table in ("level_up", "egg") and "moves" in fields:
            rows = fields["moves"]
            if not isinstance(rows, list):
                raise RomError("Moves require a list")
            if table == "level_up":
                if len(rows) > 127:
                    raise RomError("A level-up list supports at most 127 entries")
                for row in rows:
                    if not isinstance(row, dict) or set(row) != {"move", "level"}:
                        raise RomError("Malformed level-up entry")
                    _number(row["move"], self.move_count - 1, "move", 1)
                    _number(row["level"], 100, "level")
            else:
                if len(rows) > EGG_MOVE_LIMIT and rows != baseline["moves"]:
                    raise RomError(f"The native egg move buffer supports at most {EGG_MOVE_LIMIT} moves per species")
                for move in rows:
                    _number(move, self.move_count - 1, "move", 1)
        elif table in ("tm", "tutor") and "compatible" in fields:
            rows = fields["compatible"]
            count = 128 if table == "tm" else 127
            if not isinstance(rows, list) or len(rows) != count or any(type(value) is not bool for value in rows):
                raise RomError(f"compatible requires {count} booleans")
        elif table in ("tm_moves", "tutor_moves") and "move" in fields:
            _number(fields["move"], self.move_count - 1, "move", 1)
        elif table == "dex":
            if "category" in fields:
                encode_text(fields["category"], 12)
            for key in ("height", "weight"):
                if key in fields:
                    _number(fields[key], 65535, key)
            if "description" in fields and len(encode_text(fields["description"])) > 4096:
                raise RomError("Dex description exceeds 4096 encoded bytes")

    def _legacy_teaching_valid(self):
        from . import teaching_extra, teaching_legacy
        rom = self.rom
        if (teaching_legacy.ADDRESS, teaching_legacy.ADDRESS + teaching_legacy.SIZE) not in rom.allocations:
            return False
        try:
            bundle = struct.unpack('<I', rom.read(0x6e0b8, 4))[0] - 0x08000000 - 257
            offset = teaching_extra.READER.index(struct.pack('<I', 0x09f10400))
            bits = struct.unpack('<I', rom.read(bundle + 104 + offset, 4))[0] - 0x08000000
            project = SimpleNamespace(rom=rom, adapter=self)
            return not teaching_extra.validate(project) and not teaching_legacy.validate(project, bundle, bits)
        except (RomError, OSError, struct.error, ValueError):
            return False

    def _validate_bytes(self, table, index, legacy_teaching_valid=None):
        _, at = self._table(table, index)
        source_index = index if index < len(self._source_records[table]) else self.move_addition.template_for(index) if table == "moves" else 1
        source_at = type(self).tables[table]["offset"] + source_index * type(self).tables[table]["stride"]
        spans, fixed_name = [], None
        reserved = (table in ("species", "evolutions", "level_up", "tm", "tutor") and index in (0, 412)) or (table == "moves" and index == 0)
        if table == "species":
            spans = [(at, 28), (self.species_offset("species_names") + index * 11, 11), (self.species_offset("species_abilities") + index * 6, 6)]
            fixed_name = spans[1]
            undocumented = [(at + 22, source_at + 22, 6)]
            if index >= 1320:
                from .native_next103_mega_routes import route_state

                routes = route_state(self.rom)
                if routes is None:
                    raise RomError("Species expansion lacks its verified Mega donor")
                species, donor, *_ = routes['records'][index - 1320]
                previous_stats = 0x1110C00
                if (species != index or (previous_stats, previous_stats + 1320 * 28) not in self.rom.allocations
                        or self.rom.read(at + 22, 6) != self.rom.read(previous_stats + donor * 28 + 22, 6)):
                    raise RomError("Read-only Mega species data differs from its donor")
                undocumented = []
            elif index < 1200 and self.rom.read(at + 27, 1) != self.rom.source[source_at + 27:source_at + 28]:
                if legacy_teaching_valid is None:
                    legacy_teaching_valid = self._legacy_teaching_valid()
                if legacy_teaching_valid:
                    undocumented = [(at + 22, source_at + 22, 5)]
        elif table == "moves":
            spans = [(at, 12), (self.move_offset("names") + index * 13, 13)]
            fixed_name = spans[1]
            undocumented = [(at + 9, source_at + 9, 1), (at + 11, source_at + 11, 1)]
            if index == 635:
                from .champions_toxic_thread import recognize
                if recognize(self.rom, index, self.rom.read(at, 12)):
                    undocumented = undocumented[1:]
            if index >= 938 and source_index == 359:
                from . import native_spin_out as spin
                template, source, fields, _, _ = spin.MAPPING
                expected = bytearray(source)
                expected[9] = spin.STAT_PARAMETER
                for field, offset in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                                      ("priority", 7), ("flags", 8), ("category", 10)):
                    expected[offset] = fields[field]
                if self.rom.read(at, 12) == expected:
                    undocumented = undocumented[1:]
            if index >= 938:
                from . import native_double_shock as shock
                if (source_index == shock.TEMPLATE and shock.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(shock.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_fillet_away as fillet
                if (source_index == fillet.TEMPLATE and fillet.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(fillet.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_tidy_up as tidy
                if (source_index == tidy.TEMPLATE and tidy.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(tidy.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_voice_noise as voice
                if (source_index == voice.TEMPLATE and voice.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(voice.ANIMATIONS + index * 4, 4), self.move_offset('descriptions'))):
                    undocumented = []
                from . import native_dragon_cheer as cheer
                if (source_index == cheer.TEMPLATE and cheer.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(cheer.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_salt_cure as salt
                if (source_index == salt.TEMPLATE and salt.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(salt.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_syrup_bomb as syrup_bomb
                if (source_index == syrup_bomb.TEMPLATE and syrup_bomb.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(syrup_bomb.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_revival_blessing as revival
                if (source_index == revival.TEMPLATE and revival.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(revival.ANIMATIONS + index * 4, 4))):
                    undocumented = []
                from . import native_spicy_extract as spicy
                if (source_index == spicy.TEMPLATE and spicy.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(spicy.ANIMATIONS + index * 4, 4))):
                    undocumented = undocumented[1:]
                from . import native_mortal_spin as mortal
                if (source_index == mortal.TEMPLATE and mortal.recognize(
                        self.rom, index, self.rom.read(at, 12),
                        self.rom.read(mortal.ANIMATIONS + index * 4, 4))):
                    undocumented = undocumented[1:]
        elif table == "dex":
            fixed_name = (at, 12)
            undocumented = ([(at + 20, source_at + 22, 8)] if self.tables["dex"]["stride"] == 28
                            else [(at + 20, source_at + 20, 12)])
        else:
            undocumented = []
            if reserved:
                spans = [(at, self.tables[table]["stride"])]
        if reserved:
            source_spans = [(source_at, spans[0][1])]
            if table == "species":
                source_spans += [(0xF2B790 + source_index * 11, 11), (0x17A0000 + source_index * 6, 6)]
            elif table == "moves":
                source_spans += [(0x1D3022C + source_index * 13, 13)]
            if any(self.rom.read(start, size) != self.rom.source[old:old + size] for (start, size), (old, _) in zip(spans, source_spans)):
                raise RomError("Engine-reserved sentinel/egg bytes were changed")
        if any(self.rom.read(start, size) != self.rom.source[old:old + size] for start, old, size in undocumented):
            raise RomError("Undocumented structure bytes were changed")
        if fixed_name:
            start, size = fixed_name
            raw = self.rom.read(start, size)
            original = source_at if table == "dex" else start
            if raw != self.rom.source[original:original + size] and b"\xff" not in raw:
                raise RomError("Fixed-width text lacks its terminator")
        if table in ("level_up", "dex") or (table == "moves" and index):
            pointer_at = at if table == "level_up" else at + 16 if table == "dex" else self.move_offset("descriptions") + (index - 1) * 4
            if table == "level_up" and self.rom.read(pointer_at, 4) == bytes(4):
                if self.rom.source[source_at:source_at + 4] != bytes(4):
                    raise RomError("A null level-up pointer was introduced")
                return
            start = self.rom.pointer(pointer_at)
            end = self._read_levels(start)[1] if table == "level_up" else self._description(start)[1]
            if table == "level_up":
                rows = self._read_levels(start)[0]
                if self.rom.read(start + len(rows) * 3, 3) != b"\x00\x00\xff":
                    raise RomError("Level-up list does not use the verified native terminator")
            source_spans = (self._level_source if table == "level_up" else self._dex_source if table == "dex" else self._move_description_source).values()
            if not any(a == start and end <= b for a, b in list(source_spans) + self.rom.allocations):
                if table != "moves":
                    raise RomError("Data pointer or payload exceeds its verified source/allocation range")
                from .native_raging_bull import valid_description
                if not valid_description(self.rom, index, self.rom.read(at, 12), start, end):
                    from .native_tidy_up import valid_description
                    if not valid_description(self.rom, index, self.rom.read(at, 12), start, end):
                        from .native_doodle import valid_description
                        if not valid_description(self.rom, index, self.rom.read(at, 12), start, end):
                            from .native_dragon_cheer import valid_description
                            if not valid_description(self.rom, index, self.rom.read(at, 12), start, end):
                                from .native_rage_fist import valid_description
                                if not valid_description(self.rom, index, self.rom.read(at, 12), start, end):
                                    from .native_salt_cure import valid_description
                                    if not valid_description(self.rom, index, self.rom.read(at, 12), start, end):
                                        raise RomError("Data pointer or payload exceeds its verified source/allocation range")

    def validate(self):
        self._sync_layout()
        issues = []
        legacy_teaching_valid = self._legacy_teaching_valid()
        try:
            egg_lists = self._egg_lists()
            for species, moves in egg_lists.items():
                if len(moves) > EGG_MOVE_LIMIT:
                    severity = "warning" if self._egg_source.get(species) == moves else "error"
                    issues.append({"severity": severity, "message": f"egg[{species}]: {len(moves)} entries exceed native {EGG_MOVE_LIMIT}-move buffer; unchanged source entries are preserved and the engine ignores the excess"})
        except ValueError as exc:
            egg_lists = None
            issues.append({"severity": "error", "message": f"egg: {exc}"})
        for table in self.tables:
            if table in self.catalogs.tables:
                continue
            indices = range(self.tables[table]["count"])
            if table == "egg" and egg_lists is None:
                continue
            for index in indices:
                try:
                    record = {"id": index, "moves": egg_lists.get(index, [])} if table == "egg" else self.get_record(table, index)
                    baseline = self._baseline_record(table, index)
                    changed = {key: value for key, value in record.items() if key != "id" and value != baseline[key]}
                    self._validate_bytes(table, index, legacy_teaching_valid)
                    self._validate_fields(table, index, changed)
                except (ValueError, struct.error) as exc:
                    issues.append({"severity": "error", "message": f"{table}[{index}]: {exc}"})
        return issues + self.catalogs.validate()


Adapter = UltimateEmerald55Adapter
ADAPTERS = {ULTIMATE_SHA256: UltimateEmerald55Adapter}


def detect_adapter(rom):
    fingerprint = hashlib.sha256(rom.source).hexdigest()
    factory = ADAPTERS.get(fingerprint)
    if factory is None:
        raise RomError(fingerprint_diagnosis(fingerprint))
    return factory(rom)
