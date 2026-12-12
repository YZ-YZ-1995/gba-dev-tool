"""Fingerprint-locked UE55 move 938, with explicit allocation and native relocation.

The extension reuses Pound or the reviewed Aqua Cutter mapping based on Slash.
All reviewed native references follow the relocated tables.
"""

import struct

from .adapters import MOVE_SCALARS, decode_text, encode_text, _number
from .native_catalog import effect_templates
from .rom import GBA_BASE, RomError


VERIFIED_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
NEW_MOVE_ID = 938
VERIFIED_TEMPLATE = 1
# Both remain the reviewed default/tuned mappings; arbitrary native templates are
# now accepted only when their effect fingerprint is uniquely identifiable.
BASELINE_TEMPLATES = (1, 163)
AQUA_CUTTER_TEMPLATE = 163
STATS = 0x1D863B9
NAMES = 0x1D3022C
DESCRIPTIONS = 0x1D2AD00
ANIMATIONS = 0x1D0AB00
NEW_ANIMATION = ANIMATIONS + NEW_MOVE_ID * 4
RANDOM_MAXIMUM = 0x1D53DAC
PP_REFERENCES = (0x38850, 0x389F8, 0x69188, 0x69230, 0x6B82C)
DESCRIPTION_REFERENCES = (0x1C3EFC, 0x1D2AC8)
SLICING_TABLE, SLICING_REFERENCE = 0x1D74396, 0x1D5F338
SLICING_MOVES = (15, 75, 163, 210, 314, 332, 348, 400, 403, 404, 427, 440, 533, 534, 548, 632, 764, 909, 923)
EVIDENCE = (
    (0xA3A10, "00b5011c0904090c"),
    (0xA3A28, "0648012200f00cf8"),
    (0xA3A44, "00abd009"),
    (0xA3A78, "404680008246"),
    (0xA3AEC, "404680008246"),
    (0xA3B56, "0098504400680d490860"),
    (0x1D0BB18, "08"),
    (0x38830, "20884200121892000548"),
    (0x38992, "20884200121892001748"),
    (0x69172, "30884200121892000348"),
    (0x69214, "00884200121892000448"),
    (0x6B7EE, "00884200121892000d48"),
    (0x1D53D48, "1848f1f70ffb0130"),
    (RANDOM_MAXIMUM, "a9030000"),
    (NEW_ANIMATION, "18bbd009"),
    (0x1D5F0EA, "93494f2b00d1b7e0cbe0"),
    (0x1D5F262, "3000fff7ecfe002818d10ee0"),
    (0x1D5F29E, "c0246401"),
    (SLICING_REFERENCE, "9643d709"),
    (0x1D5F040, "054a0b88934204d002318342f9d1012000e000207047"),
    (0x1D5DCDE, "337a5b0602d501342406240e"),
    (0x1D5F068, "0b4ad018037a10b50c00db0701d400200ce0"),
)
EDITABLE = {"name", "description", "power", "type", "accuracy", "pp", "priority", "flags", "category"}


def _matches(data, target):
    needle = struct.pack("<I", GBA_BASE + target)
    found, at = [], 0
    while (at := data.find(needle, at)) >= 0:
        found.append(at)
        at += 1
    return found


class MoveAddition:
    def __init__(self, rom, adapter):
        if (getattr(adapter, "id", None) != "ultimate-emerald-55"
                or getattr(adapter, "rom", None) is not rom or rom.sha256 != VERIFIED_SHA256):
            raise RomError("Move addition requires the verified Ultimate Emerald 5.5 source ROM")
        self.rom, self.adapter = rom, adapter
        # Derived from source bytes, not from a hand-written allow-list. The
        # fingerprint lets undo/redo and project replay recover the template.
        self.templates = effect_templates(rom.source)
        for at, expected in EVIDENCE:
            raw = bytes.fromhex(expected)
            if rom.source[at:at + len(raw)] != raw:
                raise RomError(f"Move extension native evidence differs at 0x{at:X}")
        if rom.source[SLICING_TABLE:SLICING_TABLE + 40] != struct.pack("<20H", *SLICING_MOVES, 65535):
            raise RomError("Sharpness slicing list differs from the verified source")
        self.references = {"stats": [(at, 0) for at in _matches(rom.source, STATS)],
                           "names": [(at, 0) for at in _matches(rom.source, NAMES)],
                           "descriptions": [(at, 0) for at in DESCRIPTION_REFERENCES]}
        if len(self.references["stats"]) != 271 or len(self.references["names"]) != 57:
            raise RomError("Move table native reference inventory differs from the verified source")
        self.references["stats"].extend((at, 4) for at in PP_REFERENCES)
        for name, refs in self.references.items():
            original = {"stats": STATS, "names": NAMES, "descriptions": DESCRIPTIONS}[name]
            for at, delta in refs:
                if struct.unpack_from("<I", rom.source, at)[0] != GBA_BASE + original + delta:
                    raise RomError(f"Move extension source reference differs at 0x{at:X}")
        for refs in self.references.values():
            for at, _ in refs:
                if not rom._writable(at, at + 4):
                    rom.authorize(at, at + 4, "UE55 move table native reference")
        for at, label in ((RANDOM_MAXIMUM, "UE55 random move maximum"),
                          (NEW_ANIMATION, "UE55 new move 938 animation"),
                          (SLICING_REFERENCE, "UE55 Sharpness slicing list reference")):
            if not rom._writable(at, at + 4):
                rom.authorize(at, at + 4, label)

    @property
    def active(self):
        return any(self.rom.pointer(refs[0][0]) != original for refs, original in (
            (self.references["stats"], STATS), (self.references["names"], NAMES),
            (self.references["descriptions"], DESCRIPTIONS)))

    @property
    def new_id_count(self):
        from .capacity import new_id_count
        return new_id_count(self.rom, "moves") if self.active else 0

    @property
    def layout(self):
        return {name: self.offset(name) for name in self.references} | {
            "count": 938 + max(0, self.new_id_count)}

    def offset(self, key):
        return self.rom.pointer(self.references[key][0][0])

    @property
    def template_id(self):
        """Recover the source template from bytes that edits are required to preserve."""
        if not self.active:
            return VERIFIED_TEMPLATE
        return self.template_for(NEW_MOVE_ID)

    def template_for(self, ident):
        """Recover each new row's template independently, including after replay."""
        if type(ident) is not int or not NEW_MOVE_ID <= ident < self.layout["count"]:
            raise RomError("Native template recovery requires an allocated new move ID")
        animation = struct.unpack("<I", self.rom.read(ANIMATIONS + ident * 4, 4))[0]
        row = self.rom.read(self.layout["stats"] + ident * 12, 12)
        fingerprint = (row[0], row[5], row[6], row[9], row[11])
        matches = [index for index, entry in self.templates.items()
                   if tuple(entry["fingerprint"]) == fingerprint and entry["animation"] == animation]
        if len(matches) != 1:
            from .native_torque import MAPPINGS
            matches = []
            for template, source, fields, _, _ in MAPPINGS.values():
                expected = bytearray(source)
                for field, offset in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                                      ("chance", 5), ("target", 6), ("priority", 7), ("flags", 8), ("category", 10)):
                    expected[offset] = fields[field]
                if (row == expected and self.rom.source[STATS + template * 12:STATS + (template + 1) * 12] == source
                        and animation == struct.unpack_from("<I", self.rom.source, ANIMATIONS + template * 4)[0]):
                    matches.append(template)
            if len(matches) != 1:
                from . import torch_song_evidence as song
                template, source, fields, _, _ = song.MAPPING
                expected = bytearray(source)
                for field, offset in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                                      ("chance", 5), ("priority", 7), ("flags", 8), ("category", 10)):
                    expected[offset] = fields[field]
                if (row == expected and self.rom.source[STATS + template * 12:STATS + (template + 1) * 12] == source
                        and animation == struct.unpack_from("<I", self.rom.source, ANIMATIONS + template * 4)[0]):
                    matches = [template]
            if len(matches) != 1:
                from . import native_spin_out as spin
                template, source, fields, _, _ = spin.MAPPING
                expected = bytearray(source)
                expected[9] = spin.STAT_PARAMETER
                for field, offset in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                                      ("priority", 7), ("flags", 8), ("category", 10)):
                    expected[offset] = fields[field]
                if (row == expected and self.rom.source[STATS + template * 12:STATS + (template + 1) * 12] == source
                        and animation == struct.unpack_from("<I", self.rom.source, ANIMATIONS + template * 4)[0]):
                    matches = [template]
            if len(matches) != 1:
                from . import native_make_it_rain as rain
                if (ident == rain.MOVE and row == rain.ROW
                        and self.rom.source[STATS + rain.TEMPLATE * 12:STATS + (rain.TEMPLATE + 1) * 12] == rain.SOURCE_ROW
                        and animation == struct.unpack_from("<I", self.rom.source, ANIMATIONS + rain.TEMPLATE * 4)[0]):
                    matches = [rain.TEMPLATE]
            if len(matches) != 1:
                from . import native_axe_kick as axe
                if axe.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [axe.TEMPLATE]
            if len(matches) != 1:
                from . import native_comeuppance as comeuppance
                if comeuppance.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [comeuppance.TEMPLATE]
            if len(matches) != 1:
                from . import native_double_shock as shock
                if shock.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [shock.TEMPLATE]
            if len(matches) != 1:
                from . import native_matcha_gotcha as matcha
                if matcha.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [matcha.TEMPLATE]
            if len(matches) != 1:
                from . import native_fillet_away as fillet
                if fillet.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [fillet.TEMPLATE]
            if len(matches) != 1:
                from . import native_mortal_spin as spin
                if spin.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [spin.TEMPLATE]
            if len(matches) != 1:
                from . import native_upper_hand as upper
                if upper.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [upper.TEMPLATE]
            if len(matches) != 1:
                from . import native_spicy_extract as spicy
                if spicy.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [spicy.TEMPLATE]
            if len(matches) != 1:
                from . import native_tidy_up as tidy
                if tidy.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [tidy.TEMPLATE]
            if len(matches) != 1:
                from . import native_doodle as doodle
                if doodle.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [doodle.TEMPLATE]
            if len(matches) != 1:
                from . import native_voice_noise as voice
                if voice.recognize(self.rom, ident, row, struct.pack('<I', animation), self.offset('descriptions')):
                    matches = [voice.TEMPLATE]
            if len(matches) != 1:
                from . import native_dragon_cheer as cheer
                if cheer.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [cheer.TEMPLATE]
            if len(matches) != 1:
                from . import native_salt_cure as salt
                if salt.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [salt.TEMPLATE]
            if len(matches) != 1:
                from . import native_syrup_bomb as syrup_bomb
                if syrup_bomb.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [syrup_bomb.TEMPLATE]
            if len(matches) != 1:
                from . import native_revival_blessing as revival
                if revival.recognize(self.rom, ident, row, struct.pack('<I', animation)):
                    matches = [revival.TEMPLATE]
            if len(matches) != 1:
                raise RomError(f"New move {ident} has no uniquely verified native effect template")
        return matches[0]

    @property
    def can_add(self):
        try:
            return not self.active and not self.validate()
        except RomError:
            return False

    def prepare(self):
        return {"source_sha256": VERIFIED_SHA256, "new_id": NEW_MOVE_ID,
                "template_id": VERIFIED_TEMPLATE, "active": self.active,
                "baseline_templates": list(BASELINE_TEMPLATES),
                "identifiable_effect_templates": len(self.templates),
                "requires_approved_arena": True, "allocation_bytes": 939 * 25 + 938 * 4 + 9,
                "editable_fields": sorted(EDITABLE),
                "native_table_reference_counts": {table: len(refs) for table, refs in self.references.items()},
                "limits": ["One new move. Its effect is a uniquely identifiable native template; no new battle script is generated.",
                           "effect / chance / target stay with the chosen template; power, type, accuracy, PP, priority, flags and category are editable.",
                           "Template 163 additionally installs the reviewed Aqua Cutter mapping and Sharpness entry.",
                           "Gameplay regression remains required."]}

    def validate_fields(self, fields):
        """Validate edits to active move 938 before the adapter starts writing."""
        if not self.active or not isinstance(fields, dict):
            raise RomError("Move 938 must be active and its fields must be an object")
        row = self.rom.read(self.layout["stats"] + NEW_MOVE_ID * 12, 12)
        scalar_fields = {name: (at, maximum) for name, at, maximum in MOVE_SCALARS}
        for field, value in fields.items():
            if field in ("effect", "chance", "target"):
                at, maximum = scalar_fields[field]
                if _number(value, maximum, field) != row[at]:
                    raise RomError(f"New move {field} must retain its verified template behavior")
            elif field in scalar_fields:
                _, maximum = scalar_fields[field]
                minimum = 1 if field == "pp" else (0 if row[1] == 0 else 1) if field == "power" else 0
                _number(value, 1 if field == "category" else maximum, field, minimum)
                if field == "flags" and self.template_id == AQUA_CUTTER_TEMPLATE and value != 0x72:
                    raise RomError("Aqua Cutter mapping requires high critical-hit and non-contact flags 0x72")
            elif field == "priority":
                _number(value, 127, field, -128)
            elif field == "name":
                if not isinstance(value, str) or not value.strip():
                    raise RomError("A new move requires a nonempty name")
                encode_text(value, 13)
            elif field == "description":
                if len(encode_text(value)) > 4096:
                    raise RomError("Move description exceeds 4096 encoded bytes")
            else:
                raise RomError(f"Unknown new move field {field}")

    def add_move(self, template_id, fields):
        if not self.can_add:
            raise RomError("The verified new move 938 is already added or native references are inconsistent")
        if type(template_id) is not int or template_id not in self.templates:
            raise RomError("New move 938 requires a uniquely identifiable native effect template (see content-catalog)")
        if not isinstance(fields, dict) or set(fields) - EDITABLE:
            raise RomError("New move supports name, description, power, type, accuracy, pp, priority, flags and category")
        if not isinstance(fields.get("name"), str) or not fields["name"].strip():
            raise RomError("A new move requires a nonempty name")
        name = encode_text(fields["name"], 13)
        baseline = self.rom.source[STATS + template_id * 12:STATS + (template_id + 1) * 12]
        row = bytearray(baseline)
        if template_id == AQUA_CUTTER_TEMPLATE:
            row[2], row[8] = 11, 0x72  # Water, high critical-hit ratio, no contact.
        min_power = 0 if baseline[1] == 0 else 1
        for field, at, maximum in MOVE_SCALARS:
            if field in fields:
                minimum = 1 if field == "pp" else min_power if field == "power" else 0
                row[at] = _number(fields[field], 1 if field == "category" else maximum, field, minimum)
        if "priority" in fields:
            struct.pack_into("<b", row, 7, _number(fields["priority"], 127, "priority", -128))
        description = encode_text(fields["description"]) if "description" in fields else None
        if description is not None and len(description) > 4096:
            raise RomError("Move description exceeds 4096 encoded bytes")
        if template_id == AQUA_CUTTER_TEMPLATE and row[8] != 0x72:
            raise RomError("Aqua Cutter mapping requires high critical-hit and non-contact flags 0x72")
        with self.rom.transaction(f"Add move 938 from verified template {template_id}"):
            old_stats = self.rom.read(STATS, 938 * 12)
            old_names = self.rom.read(NAMES, 938 * 13)
            old_descriptions = self.rom.read(DESCRIPTIONS, 937 * 4)
            pointer = old_descriptions[(template_id - 1) * 4:template_id * 4]
            recovery = getattr(self, "space_recovery", None)
            if recovery is not None and recovery.active:
                recovery.retire_tables([(STATS, STATS + len(old_stats)), (NAMES, NAMES + len(old_names)),
                                        (DESCRIPTIONS, DESCRIPTIONS + len(old_descriptions))])
            names = self.rom.allocate(939 * 13)
            stats = self.rom.allocate(939 * 12)
            descriptions = self.rom.allocate(938 * 4)
            self.rom.write(stats, old_stats + row)
            self.rom.write(names, old_names + name)
            self.rom.write(descriptions, old_descriptions + pointer)
            if description is not None:
                text_at = self.rom.allocate(len(description))
                self.rom.write(text_at, description)
                self.rom.write_pointer(descriptions + 937 * 4, text_at)
            for table, target in (("stats", stats), ("names", names), ("descriptions", descriptions)):
                for at, delta in self.references[table]:
                    self.rom.write_pointer(at, target + delta)
            self.rom.write(RANDOM_MAXIMUM, struct.pack("<I", NEW_MOVE_ID))
            self.rom.write(NEW_ANIMATION, self.rom.source[ANIMATIONS + template_id * 4:ANIMATIONS + (template_id + 1) * 4])
            if template_id == AQUA_CUTTER_TEMPLATE:
                slicing = self.rom.allocate(42, alignment=2)
                self.rom.write(slicing, struct.pack("<21H", *SLICING_MOVES, NEW_MOVE_ID, 65535))
                self.rom.write_pointer(SLICING_REFERENCE, slicing)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return NEW_MOVE_ID

    def validate(self):
        try:
            active, layout = self.active, self.layout
            for table, refs in self.references.items():
                if any(self.rom.pointer(at) != layout[table] + delta for at, delta in refs):
                    raise RomError(f"{table} references are not relocated consistently")
            maximum = struct.unpack("<I", self.rom.read(RANDOM_MAXIMUM, 4))[0]
            animation = self.rom.read(NEW_ANIMATION, 4)
            traits = getattr(self.adapter, "native_move_traits", None)
            if traits is not None and traits.validate():
                raise RomError("Native move trait lists are inconsistent")
            if not active:
                if (maximum != 937 or animation != self.rom.source[NEW_ANIMATION:NEW_ANIMATION + 4]
                        or (traits is None and self.rom.pointer(SLICING_REFERENCE) != SLICING_TABLE)):
                    raise RomError("Move 938 is only partly activated")
                return []
            count = max(1, self.new_id_count)
            for table, size in (("stats", (938 + count) * 12), ("names", (938 + count) * 13),
                                ("descriptions", (937 + count) * 4)):
                if not any(a == layout[table] and a + size <= b for a, b in self.rom.allocations):
                    raise RomError(f"Extended {table} require a complete registered allocation")
            if maximum != 937 + count:
                raise RomError("Random move maximum does not include every new move")
            template = self.template_id
            slicing = self.rom.pointer(SLICING_REFERENCE)
            if traits is not None:
                if template == AQUA_CUTTER_TEMPLATE and NEW_MOVE_ID not in traits.layout["slicing"]["members"]:
                    raise RomError("Aqua Cutter must remain in the native Sharpness list")
            elif template == AQUA_CUTTER_TEMPLATE:
                expected = struct.pack("<21H", *SLICING_MOVES, NEW_MOVE_ID, 65535)
                if (not any(a == slicing and slicing + len(expected) <= b for a, b in self.rom.allocations)
                        or self.rom.read(slicing, len(expected)) != expected):
                    raise RomError("Aqua Cutter requires the complete relocated Sharpness list plus move 938")
            elif slicing != SLICING_TABLE:
                raise RomError("Generic Pound mapping must preserve the original slicing list")
            baseline = self.rom.source[STATS + template * 12:STATS + (template + 1) * 12]
            row = self.rom.read(layout["stats"] + NEW_MOVE_ID * 12, 12)
            from . import torch_song_evidence as song
            if template == song.TEMPLATE and row[5] == song.FIELDS["chance"]:
                baseline = bytearray(baseline)
                baseline[5] = song.FIELDS["chance"]
            if any(row[at] != baseline[at] for at in (0, 5, 6, 9, 11)):
                raise RomError("New move effect, chance, target and reserved bytes must retain its verified template behavior")
            if template == AQUA_CUTTER_TEMPLATE and row[8] != 0x72:
                raise RomError("Aqua Cutter high critical-hit and non-contact flags differ")
            # Status/utility templates legitimately carry power 0 and category 2.
            if row[4] == 0 or row[2] > 23 or row[3] > 100 or row[10] > 2:
                raise RomError("New move has invalid PP, type, accuracy or category")
            name = self.rom.read(layout["names"] + NEW_MOVE_ID * 13, 13)
            if b"\xff" not in name or not decode_text(name).strip():
                raise RomError("New move name is empty or unterminated")
            start = self.rom.pointer(layout["descriptions"] + 937 * 4)
            end = self.rom.data.find(b"\xff", start, min(start + 4096, len(self.rom.data)))
            original = struct.unpack_from("<I", self.rom.source, DESCRIPTIONS + (template - 1) * 4)[0] - GBA_BASE
            original_end = self.rom.source.find(b"\xff", original, original + 4096)
            if end < 0 or not (start == original and end <= original_end
                               or any(a <= start <= end < b for a, b in self.rom.allocations)):
                raise RomError("New move description requires the complete template text or a registered allocation")
            for offset in range(1, count):
                ident = NEW_MOVE_ID + offset
                self.template_for(ident)
                row = self.rom.read(layout["stats"] + ident * 12, 12)
                name = self.rom.read(layout["names"] + ident * 13, 13)
                animation = self.rom.read(ANIMATIONS + ident * 4, 4)
                if b"\xff" not in name or not decode_text(name).strip():
                    raise RomError(f"New move {ident} name is empty or unterminated")
                if row[4] == 0 or animation == b"\x00" * 4:
                    raise RomError(f"New move {ident} has invalid PP or no animation slot")
            return []
        except (RomError, struct.error) as error:
            return [{"severity": "error", "message": f"move addition: {error}"}]
