"""Route independent Mega species through the existing native battle engine."""

import struct

from .rom import GBA_BASE, RomError
from .validation import rom_proof
from .wind_abilities import _assemble, _jump


FIRST_SPECIES, FORM_COUNT = 1320, 47
MEGA, REVERSE = 0xFB, 0xFF
EVOLUTION, ITEMS = 0x1D0020C, 0xD7490
ALIAS_GATE, WEIGHT_GATE = 0x1D6AD6C, 0x1D5E334
OLD_ALIAS = bytes.fromhex('0048004799de5209')
OLD_WEIGHT = bytes.fromhex('004b1847196ea708')
BATTLE_MONS = 0x02024084
YES, NO = 0x09D6ADAB, 0x09D6ADAF
ROW = struct.Struct('<4H')
FORM = struct.Struct('<7H')
ALIAS = struct.Struct('<4H')
DIRECTORY = struct.Struct('<8sI')
MAGIC = b'MEGA103R'
NEW_FORWARD_ROW = 0x8000


def _replacement(old, address):
    return old[:4] + struct.pack('<I', address | 1)


def _alias_code(table):
    # This gate is entered with hold effect 139 just compared in the caller.
    # Keep the native equality path for every ordinary stone. Only a precisely
    # bound secondary form may use the same stone's different primary target.
    return _assemble([
        ('h', 0xB436), ('b', 1, 'no'),
        ('h', 0x8898, 0x4286), ('b', 0, 'yes'),
        ('h', 0x2C8B), ('b', 1, 'no'),
        ('h', 0x9A07, 0x2AFB), ('b', 1, 'no'),
        ('h', 0x881A, 0x2AFB), ('b', 1, 'no'),
        ('h', 0x9D06, 0x9C05, 0x885A, 0x42A2), ('b', 1, 'no'),
        ('ldr', 1, table), ('label', 'next'),
        ('h', 0x880A, 0x2A00), ('b', 0, 'no'),
        ('h', 0x4296), ('b', 1, 'advance'),
        ('h', 0x884A, 0x4295), ('b', 1, 'advance'),
        ('h', 0x888A, 0x4290), ('b', 1, 'advance'),
        ('h', 0x88CA, 0x4294), ('b', 0, 'yes'),
        ('label', 'advance'), ('h', 0x3108), ('b', 14, 'next'),
        ('label', 'yes'), ('h', 0xBC36), *_jump(YES),
        ('label', 'no'), ('h', 0xBC36), *_jump(NO),
    ])


def _weight_code(table):
    # The weight helper is past the ordinary Pokédex weight lookup. Supply the
    # individual form's weight before the existing Autotomize, ability and
    # held-item pipeline, including when Transform copies the independent ID.
    previous, = struct.unpack_from('<I', OLD_WEIGHT, 4)
    return _assemble([
        ('h', 0xB407, 0x2D03), ('b', 8, 'native'),
        ('h', 0x2258, 0x436A), ('ldr', 3, BATTLE_MONS),
        ('h', 0x189B, 0x881A), ('ldr', 1, FIRST_SPECIES),
        ('h', 0x1A52, 0x2A00 | (FORM_COUNT - 1)), ('b', 8, 'native'),
        ('h', 0x0052), ('ldr', 1, table), ('h', 0x5A8C),
        ('label', 'native'), ('h', 0xBC07),
        ('ldr', 3, previous), ('h', 0x4718),
    ])


def _parts(records):
    if len(records) != FORM_COUNT or tuple(row[0] for row in records) != tuple(
            range(FIRST_SPECIES, FIRST_SPECIES + FORM_COUNT)):
        raise RomError('The independent Mega species range differs')

    by_stone = {}
    slots = set()
    for ident, base, stone, prior, encoded_slot, item_target, weight in records:
        slot = encoded_slot & ~NEW_FORWARD_ROW
        added = bool(encoded_slot & NEW_FORWARD_ROW)
        if (not 0 < base < FIRST_SPECIES or not 0 < prior < FIRST_SPECIES
                or not 0 < stone < 864 or not 0 < weight < 10000 or slot >= 5
                or (base, slot) in slots
                or (not added and prior != base) or (added and item_target != prior)):
            raise RomError(f'Invalid independent Mega route for species {ident}')
        slots.add((base, slot))
        by_stone.setdefault(stone, []).append((ident, base, item_target))

    item_targets = {}
    aliases = []
    for stone, routes in sorted(by_stone.items()):
        if len(routes) == 1:
            primary = routes[0]
        else:
            primaries = [row for row in routes if row[1] == row[2]]
            if len(primaries) != 1:
                raise RomError(f'Shared Mega stone {stone} has no unique primary target')
            primary = primaries[0]
            for target, base, prior_item in routes:
                if prior_item != primary[2]:
                    raise RomError(f'Shared Mega stone {stone} has inconsistent previous targets')
                if target != primary[0]:
                    aliases.append((primary[0], base, target, stone))
        item_targets[stone] = (primary[2], primary[0])

    if len(aliases) != 2 or sum(bool(row[4] & NEW_FORWARD_ROW) for row in records) != 3:
        raise RomError('The shared stones or Mega Z routes differ')
    return item_targets, b''.join(ALIAS.pack(*row) for row in aliases) + b'\0\0'


def _table_bytes(records, aliases):
    return (b''.join(FORM.pack(*row) for row in records) + aliases
            + struct.pack(f'<{FORM_COUNT}H', *(row[6] for row in records)))


def _patches(rom, records, item_targets):
    evolutions, items = rom.pointer(EVOLUTION), rom.pointer(ITEMS)
    patches = []
    for ident, base, stone, prior, encoded_slot, _, _ in records:
        slot = encoded_slot & ~NEW_FORWARD_ROW
        at = evolutions + 40 * base + ROW.size * slot
        old = bytes(ROW.size) if encoded_slot & NEW_FORWARD_ROW else ROW.pack(MEGA, stone, prior, 0)
        patches.append((at, old, ROW.pack(MEGA, stone, ident, 0)))
    for stone, (old, new) in item_targets.items():
        patches.append((items + 44 * stone + 40, struct.pack('<I', old), struct.pack('<I', new)))
    return tuple(patches)


def _records(rom, forms):
    evolutions, items = rom.pointer(EVOLUTION), rom.pointer(ITEMS)
    result = []
    for form in forms:
        at = evolutions + 40 * form.base_species
        item = items + 44 * form.stone
        if rom.read(item + 18, 1) != b'\x8b':
            raise RomError(f'Item {form.stone} is not a Mega stone')
        item_target, = struct.unpack('<I', rom.read(item + 40, 4))
        slot = form.route_slot
        if slot is None:
            slot = next((index | NEW_FORWARD_ROW for index in range(5)
                         if rom.read(at + ROW.size * index, ROW.size) == bytes(ROW.size)), None)
            if slot is None:
                raise RomError(f'No native evolution entry is available for Mega Z species {form.base_species}')
        result.append((form.species, form.base_species, form.stone, form.previous_target,
                       slot, item_target, form.weight))
    return tuple(result)


def _owned(rom, pointer, data):
    at = pointer - GBA_BASE
    return at % 4 == 0 and (at, at + len(data)) in rom.allocations and rom.read(at, len(data)) == data


@rom_proof
def route_state(rom):
    """Recognize both hooks and all rewritten rows without invoking the old owners."""
    head = rom.read(ALIAS_GATE, len(OLD_ALIAS))
    if head[:4] != OLD_ALIAS[:4] or head == OLD_ALIAS:
        return None
    alias_code_size = len(_alias_code(0))
    alias = rom.pointer(ALIAS_GATE + 4) - 1 + GBA_BASE
    raw = rom.read(alias - GBA_BASE + alias_code_size, DIRECTORY.size)
    magic, table = DIRECTORY.unpack(raw)
    if magic != MAGIC:
        return None
    records_size = FORM_COUNT * FORM.size
    records = tuple(FORM.iter_unpack(rom.read(table - GBA_BASE, records_size)))
    items, aliases = _parts(records)
    weight_table = table + records_size + len(aliases)
    weight = rom.pointer(WEIGHT_GATE + 4) - 1 + GBA_BASE
    if (head != _replacement(OLD_ALIAS, alias)
            or rom.read(WEIGHT_GATE, 8) != _replacement(OLD_WEIGHT, weight)
            or not _owned(rom, alias, _alias_code(table + records_size) + raw)
            or not _owned(rom, weight, _weight_code(weight_table))
            or not _owned(rom, table, _table_bytes(records, aliases))):
        raise RomError('The independent Mega runtime differs')

    patches = (*_patches(rom, records, items),
               (ALIAS_GATE, OLD_ALIAS, head),
               (WEIGHT_GATE, OLD_WEIGHT, rom.read(WEIGHT_GATE, 8)))
    if any(rom.read(at, len(after)) != after for at, _, after in patches):
        raise RomError('An installed independent Mega route or stone target differs')
    evolutions = rom.pointer(EVOLUTION)
    for ident, base, *_ in records:
        row = rom.read(evolutions + 40 * ident, 40)
        method, preserve, target, extra = ROW.unpack_from(row)
        if method != REVERSE or preserve not in (0, 1) or target != base or extra or any(row[8:]):
            raise RomError(f'Battle reversion for independent Mega species {ident} differs')
    return {'records': records, 'item_targets': {key: target for key, (_, target) in items.items()},
            'patches': patches, 'addresses': (table, alias, weight)}


def previous_patches(rom):
    state = route_state(rom)
    return () if state is None else state['patches']


def previous_weight(rom, offset):
    if rom.read(WEIGHT_GATE, 8) != OLD_WEIGHT:
        state = route_state(rom)
        if state is not None and offset == state['addresses'][2] - GBA_BASE:
            return struct.unpack_from('<I', OLD_WEIGHT, 4)[0] - GBA_BASE - 1
    return offset


def install(project, forms, *, allocate):
    """Write the new forward entries, stones and battle-only routing in the active transaction."""
    rom = project.rom
    if rom.read(ALIAS_GATE, 8) != OLD_ALIAS or rom.read(WEIGHT_GATE, 8) != OLD_WEIGHT:
        raise RomError('The next102 Mega and weight hooks are required')
    records = _records(rom, forms)
    item_targets, aliases = _parts(records)
    patches = _patches(rom, records, item_targets)
    if any(rom.read(at, len(before)) != before for at, before, _ in patches):
        raise RomError('An original Mega route or stone target differs')
    evolutions = rom.pointer(EVOLUTION)
    if any(rom.read(evolutions + 40 * ident, 40) != ROW.pack(REVERSE, 0, base, 0) + bytes(32)
           for ident, base, *_ in records):
        raise RomError('An independent Mega species is missing its native battle reversion row')

    table = allocate(_table_bytes(records, aliases))
    start_aliases = table + FORM_COUNT * FORM.size
    alias = allocate(_alias_code(start_aliases) + DIRECTORY.pack(MAGIC, table))
    weight = allocate(_weight_code(start_aliases + len(aliases)))
    for at, _, after in patches:
        rom.write(at, after)
    rom.write(ALIAS_GATE, _replacement(OLD_ALIAS, alias))
    rom.write(WEIGHT_GATE, _replacement(OLD_WEIGHT, weight))
    return route_state(rom)
