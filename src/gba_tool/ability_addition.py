"""Fingerprint-locked Earth Eater addition using UE55's native absorb scripts."""

import struct

from .adapters import encode_text
from .rom import GBA_BASE, RomError


VERIFIED_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
ABILITY_ID = 342
NAME_TABLE = 0x1D03068
DESCRIPTION_TABLE = 0x1D00218
NAME_REFERENCES = (0x1C0, 0x14F0D4, 0x14F854, 0x1C3028, 0x1D4A104, 0x1D4A300, 0x1D4A868)
DESCRIPTION_REFERENCES = (0x1C4, 0x1C3078)
HOOK = 0x1D4672C
HOOK_BEFORE = bytes.fromhex("a34b1b882407e40f")
RECORD_HOOK = 0x1D48494
RECORD_HOOK_BEFORE = bytes.fromhex("079b092b6ed00906")
DEFAULT_DESCRIPTION = "受到地面属性的招式攻击时，不会受到伤害，而是会回复最大HP的四分之一。"
EVIDENCE = (
    (0x42868, "5d5fd409"),
    (0x1D45FBC, "36007e0064039f03"),
    (0x1D466FA, "049b002b01d101f024ff"),
    (0x1D46704, "b54c23782500bb4201d101f01dff"),
    (0x1D46712, "01213800fff7d1f9002801d101f015ff"),
    (HOOK, HOOK_BEFORE.hex()),
    (RECORD_HOOK, RECORD_HOOK_BEFORE.hex()),
    (0x1D46848, "58237b43644ad318198d002904d09b8d8b4201d101f048fe"),
    (0x1D4686C, "5b789b065b0f01d001f03cfe"),
    (0x1D4687E, "938d9b0800d101235f4a5b4213605e4b514a1c19146001f06efe"),
)


def earth_eater_stub(absorb_type=4):
    """Thumb-1 only: replay the stolen instructions, then dispatch full u16 IDs.

    ``absorb_type`` is the UE55 type ID compared by ``cmp r0,#imm`` (0x2800|imm).
    The default 4 is Ground and produces the exact bytes verified with Unicorn.
    """
    if type(absorb_type) is not int or not 0 <= absorb_type <= 23:
        raise RomError("Absorb type must be a UE55 type ID in 0..23")
    # Literal loads are generated from their actual PC, keeping the code relocatable.
    words = [0, 0x881B, 0x0724, 0x0FE4, 0, 0x4283, 0xD104,
             0x9803, 0x2800 | absorb_type, 0xD103, 0, 0x4700, 0, 0x4700, 0, 0x4700]
    literals = [0x0203F008, ABILITY_ID, GBA_BASE + 0x1D46849,
                GBA_BASE + 0x1D46735, GBA_BASE + 0x1D4854D]
    for instruction, register, literal in [(0, 3, 0), (4, 0, 1), (10, 0, 2), (12, 0, 3), (14, 0, 4)]:
        displacement = 32 + literal * 4 - ((instruction * 2 + 4) & ~3)
        assert 0 <= displacement <= 1020 and displacement % 4 == 0
        words[instruction] = 0x4800 | register << 8 | displacement // 4
    return struct.pack("<16H5I", *words, *literals)


def record_ability_stub(*, legacy_342_only=False):
    """Keep added u16 identities in this dispatcher's successful-ability record.

    IDs below342 retain the original truncation behavior. The legacy encoding
    remains readable so old projects can migrate explicitly and undo the change.
    This local record repair does not implement any added ability's mechanics.
    """
    words = [0x9B07, 0x2B09, 0xD006, 0, 0x4299, 0xD001,
             0x0609, 0x0E09, 0, 0x4718, 0, 0x4718]
    if not legacy_342_only:
        words[5] = 0xD201  # BCS: added IDs >=342 skip the old u8 narrowing.
    literals = [ABILITY_ID, GBA_BASE + 0x1D4849F, GBA_BASE + 0x1D48579]
    for instruction, literal in [(3, 0), (8, 1), (10, 2)]:
        displacement = 24 + literal * 4 - ((instruction * 2 + 4) & ~3)
        assert 0 <= displacement <= 1020 and displacement % 4 == 0
        words[instruction] = 0x4B00 | displacement // 4
    return struct.pack("<12H3I", *words, *literals)


class AbilityAddition:
    def __init__(self, rom, adapter):
        if (getattr(adapter, "id", None) != "ultimate-emerald-55"
                or getattr(adapter, "rom", None) is not rom or rom.sha256 != VERIFIED_SHA256):
            raise RomError("Ability addition requires the verified Ultimate Emerald 5.5 source ROM")
        self.rom = rom
        for at, expected in EVIDENCE:
            raw = bytes.fromhex(expected)
            if rom.source[at:at + len(raw)] != raw:
                raise RomError(f"Earth Eater native evidence differs at 0x{at:X}")
        for references, table in [(NAME_REFERENCES, NAME_TABLE), (DESCRIPTION_REFERENCES, DESCRIPTION_TABLE)]:
            for at in references:
                if struct.unpack_from("<I", rom.source, at)[0] != GBA_BASE + table:
                    raise RomError("Ability table reference differs from verified source")
                rom.authorize(at, at + 4, "UE55 expanded ability table reference")
        rom.authorize(HOOK, HOOK + 8, "UE55 Earth Eater absorb dispatch hook")
        rom.authorize(RECORD_HOOK, RECORD_HOOK + 8, "UE55 Earth Eater local ability record hook")

    @property
    def active(self):
        return self.rom.read(HOOK, 8) != HOOK_BEFORE

    @property
    def new_id_count(self):
        from .capacity import new_id_count
        return new_id_count(self.rom, "abilities") if self.active else 0

    @property
    def layout(self):
        return {"names": self.rom.pointer(NAME_REFERENCES[0]),
                "descriptions": self.rom.pointer(DESCRIPTION_REFERENCES[0]),
                "count": ABILITY_ID + self.new_id_count}

    @property
    def can_add(self):
        return not self.active and not self.validate()

    def prepare(self):
        """Read-only plan; it grants no writable free space."""
        return {"source_sha256": VERIFIED_SHA256, "new_id": ABILITY_ID, "active": self.active,
                "requires_approved_arena": True,
                "fixed_allocation_bytes": (ABILITY_ID + 1) * 13 + (ABILITY_ID + 1) * 4
                                          + len(earth_eater_stub()) + len(record_ability_stub()),
                "allocation_bytes": (ABILITY_ID + 1) * 13 + (ABILITY_ID + 1) * 4
                                    + len(earth_eater_stub()) + len(record_ability_stub()),
                "variable_text_bytes": "description length after charmap encoding",
                "effect": "earth_eater", "trigger_parameters": {"absorb_type": "UE55 type ID 0..23; default 4 (Ground)"},
                "limits": ["Only the verified native absorb trigger is installed.",
                           "A non-Ground absorb_type needs an explicit description.",
                           "No full-game regression has been performed."]}

    def add_ability(self, fields):
        if not self.can_add:
            raise RomError("The Earth Eater ability extension is already active or inconsistent")
        if not isinstance(fields, dict) or set(fields) - {"name", "description", "effect", "absorb_type"}:
            raise RomError("New ability supports name, description, effect and absorb_type")
        if fields.get("effect", "earth_eater") != "earth_eater":
            raise RomError("Only the verified earth_eater battle effect is implemented")
        absorb_type = fields.get("absorb_type", 4)
        if type(absorb_type) is not int or not 0 <= absorb_type <= 23:
            raise RomError("absorb_type must be a UE55 type ID in 0..23")
        if absorb_type != 4 and "description" not in fields:
            raise RomError("A non-Ground absorb type requires an explicit description matching its behaviour")
        name = encode_text(fields.get("name", "土食"), 13)
        description = encode_text(fields.get("description", DEFAULT_DESCRIPTION))
        if name[0] == 255 or len(description) > 4096:
            raise RomError("Ability name must be nonempty and description at most 4096 encoded bytes")
        with self.rom.transaction("Add ability 342 Earth Eater"):
            old_names = self.rom.read(NAME_TABLE, ABILITY_ID * 13)
            old_descriptions = self.rom.read(DESCRIPTION_TABLE, ABILITY_ID * 4)
            recovery = getattr(self, "space_recovery", None)
            if recovery is not None and recovery.active:
                recovery.retire_tables([(NAME_TABLE, NAME_TABLE + len(old_names)),
                                        (DESCRIPTION_TABLE, DESCRIPTION_TABLE + len(old_descriptions))])
            names = self.rom.allocate((ABILITY_ID + 1) * 13)
            descriptions = self.rom.allocate((ABILITY_ID + 1) * 4)
            text = self.rom.allocate(len(description))
            stub = earth_eater_stub(absorb_type) + record_ability_stub()
            code = self.rom.allocate(len(stub))
            self.rom.write(names, old_names + name)
            self.rom.write(descriptions, old_descriptions + struct.pack("<I", GBA_BASE + text))
            self.rom.write(text, description)
            self.rom.write(code, stub)
            for at in NAME_REFERENCES:
                self.rom.write_pointer(at, names)
            for at in DESCRIPTION_REFERENCES:
                self.rom.write_pointer(at, descriptions)
            self.rom.write(HOOK, bytes.fromhex("00480047") + struct.pack("<I", GBA_BASE + code + 1))
            self.rom.write(RECORD_HOOK, bytes.fromhex("004b1847") + struct.pack("<I", GBA_BASE + code + len(earth_eater_stub(absorb_type)) + 1))
        return ABILITY_ID

    @property
    def active_absorb_type(self):
        """Read the configured trigger type back from the installed machine code."""
        if not self.active:
            return None
        hook = self.rom.read(HOOK, 8)
        code = struct.unpack_from("<I", hook, 4)[0] - GBA_BASE - 1
        instruction = struct.unpack_from("<H", self.rom.read(code + 16, 2))[0]
        if instruction >> 8 != 0x28 or instruction & 0xFF > 23:
            raise RomError("Installed ability trigger has an invalid type comparison")
        return instruction & 0xFF

    @property
    def record_width(self):
        """Read the successful-ability record hook version from the ROM bytes."""
        if not self.active:
            return "source"
        code = struct.unpack_from("<I", self.rom.read(HOOK + 4, 4))[0] - GBA_BASE - 1
        at = code + len(earth_eater_stub(self.active_absorb_type))
        raw = self.rom.read(at, len(record_ability_stub()))
        if raw == record_ability_stub():
            return "added_ids_u16"
        if raw == record_ability_stub(legacy_342_only=True):
            return "legacy_342_only"
        raise RomError("Unknown successful-ability record hook encoding")

    def upgrade_record_width(self):
        """Transactionally repair a verified legacy hook without reallocating it."""
        errors = self.validate()
        if errors:
            raise RomError(errors[0]["message"])
        if self.record_width != "legacy_342_only":
            return False
        code = struct.unpack_from("<I", self.rom.read(HOOK + 4, 4))[0] - GBA_BASE - 1
        at = code + len(earth_eater_stub(self.active_absorb_type))
        with self.rom.transaction("Preserve added ability record identities"):
            self.rom.write(at, record_ability_stub())
            if self.validate() or self.record_width != "added_ids_u16":
                raise RomError("Successful-ability record width migration failed verification")
        return True

    def validate(self):
        try:
            layout = self.layout
            if not self.active:
                if self.rom.read(RECORD_HOOK, 8) != RECORD_HOOK_BEFORE:
                    raise RomError("Ability record hook was activated without the battle effect hook")
                for references, original in [(NAME_REFERENCES, NAME_TABLE), (DESCRIPTION_REFERENCES, DESCRIPTION_TABLE)]:
                    if any(self.rom.pointer(at) != original for at in references):
                        raise RomError("Ability tables were relocated without the native effect hook")
                return []
            hook = self.rom.read(HOOK, 8)
            if hook[:4] != bytes.fromhex("00480047"):
                raise RomError("Unknown ability hook instructions")
            code = struct.unpack_from("<I", hook, 4)[0] - GBA_BASE - 1
            stub = earth_eater_stub(self.active_absorb_type) + record_ability_stub()
            legacy = earth_eater_stub(self.active_absorb_type) + record_ability_stub(legacy_342_only=True)
            count = max(1, self.new_id_count)
            for start, size in [(code, len(stub)), (layout["names"], (ABILITY_ID + count) * 13),
                                (layout["descriptions"], (ABILITY_ID + count) * 4)]:
                if not any(a == start and start + size <= b for a, b in self.rom.allocations):
                    raise RomError("Expanded ability data is outside a complete registered allocation")
            for offset in range(1, count):
                ident = ABILITY_ID + offset
                if b"\xff" not in self.rom.read(layout["names"] + ident * 13, 13):
                    raise RomError(f"New ability {ident} name lacks its terminator")
            if self.rom.read(code, len(stub)) not in (stub, legacy):
                raise RomError("Earth Eater machine code differs from the verified generated instructions")
            record = code + len(earth_eater_stub(self.active_absorb_type))
            if self.rom.read(RECORD_HOOK, 8) != bytes.fromhex("004b1847") + struct.pack("<I", GBA_BASE + record + 1):
                from .native_premium_grade import matches_record_hook

                if not matches_record_hook(self.rom, record):
                    raise RomError("Earth Eater local record hook is missing or inconsistent")
            for references, key in [(NAME_REFERENCES, "names"), (DESCRIPTION_REFERENCES, "descriptions")]:
                if any(self.rom.pointer(at) != layout[key] for at in references):
                    raise RomError("Not all native ability table references point to the expanded table")
            if b"\xff" not in self.rom.read(layout["names"] + ABILITY_ID * 13, 13):
                raise RomError("New ability name lacks its terminator")
            text = self.rom.pointer(layout["descriptions"] + ABILITY_ID * 4)
            end = self.rom.data.find(b"\xff", text, min(text + 4096, len(self.rom.data)))
            if end < 0 or not any(a <= text and end < b for a, b in self.rom.allocations):
                raise RomError("New ability description is outside a complete registered allocation")
            return []
        except (RomError, struct.error) as error:
            return [{"severity": "error", "message": f"ability addition: {error}"}]
