"""Fingerprint-locked UE55 item addition and native table migration.

The first slot preserves the existing addition path. Further storage relocates
the complete item/icon tables and expands the native ID sanitizer. New rows
use template 181 with either its held effect or effect 0; other effects require code.
"""

import struct

from .adapters import decode_text, encode_text, _number
from .rom import GBA_BASE, RomError


VERIFIED_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
ITEM_TABLE = 0xFC2C7C
ITEM_STRIDE = 44
NEW_ITEM_ID = 800
NEW_ITEM_OFFSET = ITEM_TABLE + NEW_ITEM_ID * ITEM_STRIDE
ICON_TABLE = 0xFCBFF4
ICON_REFERENCES = (0x1B0034, 0x1F000CC)
VERIFIED_TEMPLATE = 181
MAX_NEW_ITEMS = 388
TABLE_REFERENCES = (0x1C8, 0xD7490, 0xD74B4, 0xD74D8, 0xD74FC, 0xD7520,
                    0xD7544, 0xD7568, 0xD758C, 0xD75B0, 0xD75D4, 0xD75F8,
                    0xD761C, 0xD7640, 0xD7664)
# Structured native text choices point into item name rows, with selector bytes
# 0..3, 1..11 and 0..26 respectively (artifacts/ue56-items-audit.json).
NAME_REFERENCES = dict(zip(
    (*range(0x180265C, 0x1802675, 8), *range(0x181A070, 0x181A0C1, 8),
     *range(0x181A0D0, 0x181A1A1, 8)),
    (59, 60, 61, 62, 286, 287, 357, 358, 354, 248, 249, 250, 251, 252, 253,
     4, 3, 5, 2, 1, 6, 7, 8, 9, 10, 11, 12, *range(289, 304))))
SANITIZER = 0xFD7BC4
SANITIZER_BEFORE = bytes.fromhex("03007a3bff3b002b04d0c8239b00834200d370470020fce7")
SANITIZER_PREFIX = bytes.fromhex("03007a3bff3b03d0024b984200d8704700207047")
EVIDENCE = (
    (0xD745C, "00490847c57bfd08"),
    (0xFD7BC4, "03007a3bff3b002b04d0c8239b00834200d370470020fce7"),
    (0xD74DC, "10b50004000c064cfff7baff0004000c2c2148430019807c"),
    (0x6DC14, "69f062fc0006000e182801d16004040c"),
    (0x1B0022, "044a8800d90040188018006802bc0847"),
    (0x1F00026, "c000284d2d182868"),
)
EVIDENCE += tuple((at, struct.pack("<I", GBA_BASE + ITEM_TABLE).hex()) for at in TABLE_REFERENCES)
EVIDENCE += tuple((at, struct.pack("<I", GBA_BASE + ITEM_TABLE + row * ITEM_STRIDE).hex())
                  for at, row in NAME_REFERENCES.items())


def approved_mega_target(rom, item):
    from . import native_champions_mega, native_mega_feraligatr
    if len(rom.source) >= 0x1D00214 and int.from_bytes(rom.read(0x1D00210, 4), 'little') == 1367:
        from .native_next103_mega_routes import route_state

        state = route_state(rom)
        if state is not None and item in state['item_targets']:
            return state['item_targets'][item]
    target = native_champions_mega.approved_item_target(rom, item)
    return target if target is not None else native_mega_feraligatr.approved_item_target(rom, item)


def approved_new_hold_effect(rom, item, effect):
    if effect == 139:
        return approved_mega_target(rom, item) is not None
    if (item, effect) == (833, 225):
        from .native_paradox_abilities import approved_native_dependency
        return approved_native_dependency(rom)
    if effect == 226:
        from .native_ogerpon_masks import recognized
        return recognized(rom, item)
    if (item, effect) == (836, 253):
        from .native_stat_copy import recognized
        return recognized(rom, item)
    return False


def item_layout(rom):
    """Recover the live table/count from native bytes for undo and project replay."""
    base = rom.pointer(TABLE_REFERENCES[1])
    code = rom.read(SANITIZER, 24)
    if code == SANITIZER_BEFORE:
        if base != ITEM_TABLE:
            raise RomError("Item table was relocated without its native sanitizer")
        count = 0
        while count < 58:
            ident = NEW_ITEM_ID + count
            if struct.unpack("<H", rom.read(base + ident * ITEM_STRIDE + 14, 2))[0] != ident:
                break
            count += 1
        return base, count
    if code[:20] != SANITIZER_PREFIX:
        raise RomError("Unknown native item sanitizer instructions")
    maximum = struct.unpack_from("<I", code, 20)[0]
    count = maximum - NEW_ITEM_ID + 1
    if not 2 <= count <= MAX_NEW_ITEMS or base == ITEM_TABLE:
        raise RomError("Expanded item count or table layout is invalid")
    return base, count


class ItemAddition:
    def __init__(self, rom, adapter):
        if (getattr(adapter, "id", None) != "ultimate-emerald-55"
                or getattr(adapter, "rom", None) is not rom or rom.sha256 != VERIFIED_SHA256):
            raise RomError("Item addition requires the verified Ultimate Emerald 5.5 source ROM")
        self.rom, self.adapter = rom, adapter
        for offset, expected in EVIDENCE:
            raw = bytes.fromhex(expected)
            if rom.source[offset:offset + len(raw)] != raw:
                raise RomError(f"Item extension native evidence differs at 0x{offset:X}")
        self.references = {at: 0 for at in TABLE_REFERENCES}
        self.references.update({at: row * ITEM_STRIDE for at, row in NAME_REFERENCES.items()})
        for offset in ICON_REFERENCES:
            if struct.unpack_from("<I", rom.source, offset)[0] != GBA_BASE + ICON_TABLE:
                raise RomError("Item icon reference differs from the verified source")
        row = rom.source[NEW_ITEM_OFFSET:NEW_ITEM_OFFSET + ITEM_STRIDE]
        if decode_text(row[:14]) != "New Item" or struct.unpack_from("<H", row, 14)[0] != 0:
            raise RomError("Item 800 is not the verified unassigned source record")
        rom.authorize(NEW_ITEM_OFFSET, NEW_ITEM_OFFSET + ITEM_STRIDE, "UE55 new item 800")
        for at in ICON_REFERENCES:
            rom.authorize(at, at + 4, "UE55 item icon table reference")
        for at in self.references:
            if not rom._writable(at, at + 4):
                rom.authorize(at, at + 4, "UE55 verified item table reference")
        rom.authorize(SANITIZER, SANITIZER + 24, "UE55 verified item ID sanitizer")
        adapter.item_addition = self

    @property
    def offset(self):
        return self.rom.pointer(TABLE_REFERENCES[1])

    @property
    def active(self):
        return self.offset != ITEM_TABLE or struct.unpack("<H", self.rom.read(NEW_ITEM_OFFSET + 14, 2))[0] == NEW_ITEM_ID

    @property
    def can_add(self):
        return not self.active and not self.validate()

    @property
    def new_id_count(self):
        return item_layout(self.rom)[1]

    def grow(self, count, *, allocator=None):
        """Expand storage and native reads; every appended row retains template 181."""
        from .item_numbering import is_compact

        if is_compact(self.rom):
            raise RomError("Compact item growth requires a matching native icon and save layout")
        old = self.new_id_count
        if type(count) is not int or not 1 <= old < count <= MAX_NEW_ITEMS:
            raise RomError("Item growth requires an active first ID and a larger reviewed count")
        errors = self.validate()
        if errors:
            raise RomError(errors[0]["message"])
        def allocate(size, pending_references):
            if allocator is None:
                return self.rom.allocate(size)
            return allocator(size, pending_references=pending_references)
        with self.rom.transaction(f"Expand item storage to {count} new IDs"):
            previous = self.offset
            data = bytearray(self.rom.read(previous, (NEW_ITEM_ID + old) * ITEM_STRIDE))
            old_icons = self.rom.pointer(ICON_REFERENCES[0])
            icon_data = self.rom.read(old_icons, (NEW_ITEM_ID + old) * 8)
            template = self.rom.source[ITEM_TABLE + VERIFIED_TEMPLATE * ITEM_STRIDE:
                                       ITEM_TABLE + (VERIFIED_TEMPLATE + 1) * ITEM_STRIDE]
            for ident in range(NEW_ITEM_ID + old, NEW_ITEM_ID + count):
                row = bytearray(template)
                row[:14] = encode_text(f"新道具 {ident}", 14)
                struct.pack_into("<H", row, 14, ident)
                data.extend(row)
            recovery = getattr(self, "space_recovery", None)
            if previous == ITEM_TABLE and recovery is not None and recovery.active:
                unused = ITEM_TABLE + (NEW_ITEM_ID + old) * ITEM_STRIDE
                if self.rom.read(unused, ICON_TABLE - unused) != self.rom.source[unused:ICON_TABLE]:
                    raise RomError("Uninitialized item source rows were edited; refusing to retire them")
                recovery.retire_tables([(ITEM_TABLE, ICON_TABLE)])
                # The native layout discriminator reserves the original base.
                # Smaller growth can fit directly here without calling compaction.
                self.rom.allocate(4, at=ITEM_TABLE)
            for span in ((previous, previous + (NEW_ITEM_ID + old) * ITEM_STRIDE),
                         (old_icons, old_icons + (NEW_ITEM_ID + old) * 8)):
                if span in self.rom.allocations:
                    self.rom.release(*span)
            table = allocate(len(data), [*self.references, *ICON_REFERENCES])
            self.rom.write(table, data)
            for at, addend in self.references.items():
                self.rom.write_pointer(at, table + addend)
            self.rom.write(SANITIZER, SANITIZER_PREFIX + struct.pack("<I", NEW_ITEM_ID + count - 1))
            pair = self.rom.source[ICON_TABLE + VERIFIED_TEMPLATE * 8:ICON_TABLE + (VERIFIED_TEMPLATE + 1) * 8]
            icons = allocate((NEW_ITEM_ID + count) * 8, ICON_REFERENCES)
            self.rom.write(icons, icon_data + pair * (count - old))
            for at in ICON_REFERENCES:
                self.rom.write_pointer(at, icons)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return count - old

    def prepare(self):
        """Read-only plan; it grants no writable free space."""
        return {"source_sha256": VERIFIED_SHA256, "new_id": NEW_ITEM_ID, "active": self.active,
                "requires_approved_arena": True,
                "allocation_bytes": (NEW_ITEM_ID + 1) * 8,
                "variable_text_bytes": "description length after charmap encoding",
                "verified_templates": [VERIFIED_TEMPLATE],
                "verified_acquisition": "wild_carried_item (species record +12/+14)",
                "limits": ["New items support template 181's record-based hold effect or zero, not arbitrary effects.",
                           "Shop inventory, script gifts and Pickup are not implemented.",
                           "No full-game regression has been performed."]}

    def add_item(self, template_id, fields):
        if not self.can_add:
            raise RomError("The verified new item slot 800 is already used or inconsistent")
        if type(template_id) is not int or template_id != VERIFIED_TEMPLATE:
            raise RomError("New item 800 currently supports template 181 (Macho Brace) only; other native effects are unverified")
        if not isinstance(fields, dict) or set(fields) - {"name", "price", "hold_param", "hold_effect", "description"}:
            raise RomError("New item supports name, price, hold_param, hold_effect and description")
        if not fields.get("name"):
            raise RomError("A new item requires a nonempty name")
        row = bytearray(self.rom.source[ITEM_TABLE + template_id * ITEM_STRIDE:ITEM_TABLE + (template_id + 1) * ITEM_STRIDE])
        row[:14] = encode_text(fields["name"], 14)
        struct.pack_into("<H", row, 14, NEW_ITEM_ID)
        if "price" in fields:
            struct.pack_into("<H", row, 16, _number(fields["price"], 65535, "price"))
        if "hold_param" in fields:
            row[19] = _number(fields["hold_param"], 255, "hold_param")
        if "hold_effect" in fields:
            if type(fields["hold_effect"]) is not int or fields["hold_effect"] not in (0, row[18]):
                raise RomError("New item hold effect must be 0 or the verified template effect")
            row[18] = fields["hold_effect"]
        description = encode_text(fields["description"]) if "description" in fields else None
        if description is not None and len(description) > 4096:
            raise RomError("Item description exceeds 4096 encoded bytes")
        with self.rom.transaction("Add item 800 with template callbacks"):
            source = self.rom.read(ICON_TABLE, NEW_ITEM_ID * 8)
            pair = source[template_id * 8:(template_id + 1) * 8]
            recovery = getattr(self, "space_recovery", None)
            if recovery is not None and recovery.active:
                recovery.retire_tables([(ICON_TABLE, ICON_TABLE + len(source))])
            icons = self.rom.allocate((NEW_ITEM_ID + 1) * 8)
            self.rom.write(icons, source + pair)
            for at in ICON_REFERENCES:
                self.rom.write_pointer(at, icons)
            if description is not None:
                text_at = self.rom.allocate(len(description))
                self.rom.write(text_at, description)
                struct.pack_into("<I", row, 20, GBA_BASE + text_at)
            self.rom.write(NEW_ITEM_OFFSET, row)
        return NEW_ITEM_ID

    def validate(self):
        try:
            base, count = item_layout(self.rom)
            for at, addend in self.references.items():
                if self.rom.pointer(at) != base + addend:
                    raise RomError(f"Item table reference differs at 0x{at:X}")
            row = self.rom.read(base + NEW_ITEM_ID * ITEM_STRIDE, ITEM_STRIDE)
            pointers = [self.rom.pointer(at) for at in ICON_REFERENCES]
            if not self.active:
                if row != self.rom.source[NEW_ITEM_OFFSET:NEW_ITEM_OFFSET + ITEM_STRIDE] or pointers != [ICON_TABLE] * 2:
                    raise RomError("New item slot and icon references are only partly activated")
                return []
            if base != ITEM_TABLE and not any(a == base and base + (NEW_ITEM_ID + count) * ITEM_STRIDE <= b
                                               for a, b in self.rom.allocations):
                raise RomError("Expanded item table requires one complete registered allocation")
            if count > 1 and self.rom.read(SANITIZER, 20) != SANITIZER_PREFIX:
                raise RomError("Extra item IDs require the verified expanded sanitizer")
            if pointers[0] != pointers[1] or not any(a == pointers[0] and a + (NEW_ITEM_ID + count) * 8 <= b for a, b in self.rom.allocations):
                raise RomError("New item icons require one complete registered allocation and both native references")
            original_icons = self.rom.source[ICON_TABLE:ICON_TABLE + NEW_ITEM_ID * 8]
            pair = self.rom.source[ICON_TABLE + VERIFIED_TEMPLATE * 8:ICON_TABLE + (VERIFIED_TEMPLATE + 1) * 8]
            if self.rom.read(pointers[0], len(original_icons) + count * 8) != original_icons + pair * count:
                from .item_icons import validate_table
                validate_table(self.rom, pointers[0], count)
            baseline = self.rom.source[ITEM_TABLE + VERIFIED_TEMPLATE * ITEM_STRIDE:ITEM_TABLE + (VERIFIED_TEMPLATE + 1) * ITEM_STRIDE]
            for offset in range(count):
                ident = NEW_ITEM_ID + offset
                row = self.rom.read(base + ident * ITEM_STRIDE, ITEM_STRIDE)
                if struct.unpack_from("<H", row, 14)[0] != ident or b"\xff" not in row[:14]:
                    raise RomError(f"New item {ident} identity or name is invalid")
                expected = baseline[24:]
                from .evolution_items import STONE_CALLBACK, is_evolution_item
                if is_evolution_item(self.rom, self.adapter, ident):
                    expected = expected[:3] + b'\x01' + struct.pack('<I', STONE_CALLBACK) + expected[8:]
                from .mochi import recognized as mochi_recognized, CALLBACK as MOCHI_CALLBACK, description as mochi_description
                mochi = mochi_recognized(self.rom, ident)
                if mochi:
                    expected = expected[:3] + b'\x01' + struct.pack('<I', MOCHI_CALLBACK) + expected[8:]
                from .native_terastal_items import KEY_IMPORTANCE, KEY_POCKET, is_key_orb, recognized as tera_recognized
                if (tera_callback := tera_recognized(self.rom, ident)) is not None:
                    prefix = (bytes((KEY_IMPORTANCE, 0, KEY_POCKET)) if is_key_orb(self.rom, ident)
                              else expected[:3])
                    expected = prefix + b'\x01' + struct.pack('<I', tera_callback) + expected[8:]
                from .fairy_feather import recognized
                fairy_feather = recognized(self.rom, ident)
                from .covert_cloak import recognized as cloak_recognized
                cloak = row[18] == 220 and cloak_recognized(self.rom, ident)
                from .clear_amulet import recognized as amulet_recognized
                amulet = row[18] == 221 and amulet_recognized(self.rom, ident)
                from .loaded_dice import recognized as dice_recognized
                dice = row[18] == 222 and dice_recognized(self.rom, ident)
                from .punching_glove import ITEM as GLOVE_ITEM, approved_references as glove_approved
                glove = ident == GLOVE_ITEM and row[18] == 223 and bool(glove_approved(self.rom))
                from .ability_shield import recognized as shield_recognized
                shield = row[18] == 224 and shield_recognized(self.rom, ident)
                mega_target = None
                if row[18] == 139:
                    mega_target = approved_mega_target(self.rom, ident)
                    if mega_target is not None:
                        expected = expected[:16] + struct.pack('<I', mega_target)
                if (row[18] not in (0, baseline[18]) and not (row[18] == 80 and fairy_feather)
                        and not (cloak or amulet or dice or glove or shield or mega_target is not None
                                 or approved_new_hold_effect(self.rom, ident, row[18]))) or row[24:] != expected:
                    raise RomError("New item callbacks, pocket or verified hold effect differ")
                if not decode_text(row[:14]).strip():
                    raise RomError("New item name is empty or unterminated")
                start = struct.unpack_from("<I", row, 20)[0] - GBA_BASE
                original_start = struct.unpack_from("<I", baseline, 20)[0] - GBA_BASE
                fairy_text = struct.unpack_from('<I', self.rom.source,
                                                 ITEM_TABLE + 585 * ITEM_STRIDE + 20)[0] - GBA_BASE
                if start != original_start and not (fairy_feather and start == fairy_text) and not (mochi and start == mochi_description(self.rom, ident)):
                    end = self.rom.data.find(b"\xff", start, min(start + 4096, len(self.rom.data))) if 0 <= start < len(self.rom.data) else -1
                    if end < 0 or not any(a <= start and end < b for a, b in self.rom.allocations):
                        raise RomError("New item description is outside a complete registered allocation")
            return []
        except (RomError, struct.error) as error:
            return [{"severity": "error", "message": f"item addition: {error}"}]
