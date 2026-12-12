"""Give and clear a saved Tera Type through the native Bag and party menus."""

import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, NEW_ITEM_ID, item_layout
from .item_numbering import is_compact
from .native_ogerpon_masks import MASKS, SPECIES as OGERPON
from .native_tera_shift import SPECIES as TERAPAGOS
from .reference_data import UE55_TYPES
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


ORB, FIRST_SHARD, STELLAR_SHARD = 804, 815, 863
KEY_POCKET, KEY_IMPORTANCE, MAX_KEY_QUANTITY = 5, 1, 999
ORDINARY_SLOTS, KEY_SLOTS, PC_SLOTS = 0x0203D030, 0x0203D1C0, 0x498
ITEMS = (ORB, *range(FIRST_SHARD, FIRST_SHARD + 18), STELLAR_SHARD)
SHARD_COST, PRICE = 50, 100
BOX_FIELD, TAG = 0x1F, 0xA0
STELLAR = 25
FIRST_MASK = min(MASKS)
SHARD_TYPES = ('NORMAL', 'FIRE', 'WATER', 'ELECTRIC', 'GRASS', 'ICE', 'FIGHTING', 'POISON', 'GROUND',
               'FLYING', 'PSYCHIC', 'BUG', 'ROCK', 'GHOST', 'DRAGON', 'DARK', 'STEEL', 'FAIRY')
TYPE_TABLE = (bytes(UE55_TYPES[kind] + 1 for kind in SHARD_TYPES)
              + bytes(MASKS[item][1] + 1 for item in sorted(MASKS)))
PARTY, MENU, ITEM = 0x020244EC, 0x0203CEC8, 0x0203CE7C
TASKS, ITEM_CB, USE_EXIT = 0x03005E00, 0x03006328, 0x0203CEE8
OPEN_PARTY = 0x080FD061
CHECK_BAG, REMOVE_BAG = 0x080D6725, 0x080D6AA5
PLAY_SE, DISPLAY, BG_COPY = 0x080A37A5, 0x081B1B5D, 0x081999BD
NO_EFFECT_TEXT = 0x085E96F6
INERT_TAIL = bytes.fromhex('0000010421e80f08000000000000000000000000')
DIRECTORY = struct.Struct('<4s7I')
MAGIC = b'TRA1'
NAMES = {ORB: '太晶珠', STELLAR_SHARD: '星晶碎块'}
MESSAGES = tuple(map(encode_text, ('太晶属性已改变。', '已取消太晶属性。')))
DESCRIPTIONS = tuple(map(encode_text, (
    '选中宝可梦，取消它的太晶属性。', '使用50枚可赋予对应太晶属性。', '使用50枚可赋予星晶属性。',
)))
REFLOWED_DESCRIPTIONS = tuple(map(encode_text, (
    '选择宝可梦，\n取消太晶属性。', '使用50枚\n赋予太晶属性。', '使用50枚\n赋予星晶属性。',
)))


def _get_type():
    # 0x1E still carries the existing hidden-ability bit. Read only 0x1F.
    return _assemble([
        ('h', 0x7FC0, 0x3800 | TAG, 0x2801), ('b', 3, 'none'),
        ('h', 0x2809), ('b', 9, 'return'), ('h', 0x280B), ('b', 3, 'none'),
        ('h', 0x2812), ('b', 9, 'return'), ('h', 0x3818, 0x2801), ('b', 8, 'none'),
        ('h', 0x3018), ('label', 'return'), ('h', 0x4770),
        ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def _selection(types):
    # r0 is the Pokémon and r1 the chosen item. Reject empty and egg slots.
    return _assemble([
        ('h', 0x7CC2, 0x2307, 0x401A, 0x2A02), ('b', 1, 'refuse'),
        ('h', 0x8C02, 0x2A00), ('b', 0, 'refuse'),
        ('ldr', 3, ORB), ('h', 0x4299), ('b', 0, 'clear'),
        ('ldr', 3, STELLAR_SHARD), ('h', 0x4299), ('b', 0, 'stellar'),
        ('ldr', 3, FIRST_SHARD), ('h', 0x1AC9, 0x2911), ('b', 8, 'refuse'),
        ('ldr', 3, types), ('h', 0x5C59), ('b', 14, 'species'),
        ('label', 'stellar'), ('h', 0x2100 | STELLAR),
        ('label', 'species'), ('ldr', 3, TERAPAGOS), ('h', 0x429A), ('b', 1, 'ogerpon'),
        ('h', 0x2900 | STELLAR), ('b', 1, 'refuse'), ('b', 14, 'allow'),
        ('label', 'ogerpon'), ('ldr', 3, OGERPON), ('h', 0x429A), ('b', 1, 'allow'),
        ('h', 0x8C42), ('ldr', 3, FIRST_MASK), ('h', 0x1AD2, 0x2A02), ('b', 8, 'grass'),
        ('ldr', 3, types + 18), ('h', 0x5C9A), ('b', 14, 'mask'),
        ('label', 'grass'), ('h', 0x2200 | (UE55_TYPES['GRASS'] + 1)),
        ('label', 'mask'), ('h', 0x4291), ('b', 1, 'refuse'),
        ('label', 'allow'), ('h', 0x0008, 0x4770),
        ('label', 'clear'), ('h', 0x2000, 0x4770),
        ('label', 'refuse'), ('h', 0x20FF, 0x4770),
    ])


def _apply(get_type, selection):
    # Remove the shards successfully before changing the record.
    return _assemble([
        ('h', 0xB570, 0x0004, 0x000E), *_call(selection), ('h', 0x28FF), ('b', 0, 'refuse'),
        ('h', 0x0005, 0x0020), *_call(get_type), ('h', 0x42A8), ('b', 0, 'refuse'),
        ('h', 0x2D00), ('b', 0, 'clear'),
        ('h', 0x0030, 0x2100 | SHARD_COST), *_call(CHECK_BAG), ('h', 0x2800), ('b', 0, 'refuse'),
        ('h', 0x0030, 0x2100 | SHARD_COST), *_call(REMOVE_BAG), ('h', 0x2800), ('b', 0, 'refuse'),
        ('h', 0x0029, 0x3100 | TAG, 0x2001), ('b', 14, 'write'),
        ('label', 'clear'), ('h', 0x2100, 0x2002),
        ('label', 'write'), ('h', 0x77E1, 0xBD70),
        ('label', 'refuse'), ('h', 0x2000, 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def _display(text):
    clear = text + len(MESSAGES[0])
    return _assemble([
        ('h', 0xB570, 0x000C, 0x0015, 0x2800), ('b', 0, 'refuse'),
        ('h', 0x2802), ('b', 0, 'clear'), ('ldr', 6, text), ('b', 14, 'success'),
        ('label', 'clear'), ('ldr', 6, clear),
        ('label', 'success'), ('h', 0x2301, 0x2001), ('b', 14, 'show'),
        ('label', 'refuse'), ('ldr', 6, NO_EFFECT_TEXT), ('h', 0x2300, 0x2005),
        ('label', 'show'), ('ldr', 2, USE_EXIT), ('h', 0x7013), *_call(PLAY_SE),
        ('h', 0x0030, 0x2101), *_call(DISPLAY), ('h', 0x2002), *_call(BG_COPY),
        ('h', 0x00A0, 0x1900, 0x00C0), ('ldr', 1, TASKS), ('h', 0x1840, 0x6005, 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def _choose(apply, display):
    return _assemble([
        ('h', 0xB530, 0x0004, 0x000D), ('ldr', 0, MENU), ('h', 0x7A40, 0x2805), ('b', 8, 'cancel'),
        ('h', 0x2164, 0x4348), ('ldr', 1, PARTY), ('h', 0x1840),
        ('ldr', 1, ITEM), ('h', 0x8809), *_call(apply), ('b', 14, 'show'),
        ('label', 'cancel'), ('h', 0x2000),
        ('label', 'show'), ('h', 0x0021, 0x002A), *_call(display), ('h', 0xBD30),
        ('label', 'call'), ('h', 0x4718),
    ])


def _field(choose):
    return _assemble([
        ('ldr', 2, ITEM_CB), ('ldr', 1, choose | 1), ('h', 0x6011),
        ('ldr', 3, OPEN_PARTY), ('h', 0x4718),
    ])


def _put(rom, data):
    at = _allocate_best(rom, len(data), 0, len(rom.source))
    rom.write(at, data)
    return GBA_BASE + at


def _item_row(rom, ident):
    return ITEM_STRIDE * ident + item_layout(rom)[0]


def _owner(rom):
    if not is_compact(rom) or item_layout(rom)[1] <= ORB - NEW_ITEM_ID:
        return None
    field = struct.unpack('<I', rom.read(_item_row(rom, ORB) + 28, 4))[0]
    if field == 0x080FE821:
        return None
    at = field - GBA_BASE - 1
    header = len(_field(0))
    magic, get_type, selector, apply, display, choose, types, text = DIRECTORY.unpack(
        rom.read(at + header, DIRECTORY.size))
    if magic != MAGIC:
        raise RomError('Tera field item has an unknown callback')
    field_body = _field(choose) + DIRECTORY.pack(magic, get_type, selector, apply, display, choose, types, text)
    parts = ((get_type, _get_type()), (selector, _selection(types)), (apply, _apply(get_type, selector)),
             (display, _display(text)), (choose, _choose(apply, display)), (types, TYPE_TABLE),
             (text, b''.join(MESSAGES)), (field - 1, field_body))
    for address, payload in parts:
        start = address - GBA_BASE
        if (start, start + len(payload)) not in rom.allocations or rom.read(start, len(payload)) != payload:
            raise RomError('Tera field item runtime differs')
    return {'get_type': get_type | 1, 'apply': apply | 1, 'field': field}


def recognized(rom, ident):
    if ident not in ITEMS or not is_compact(rom) or item_layout(rom)[1] <= ident - NEW_ITEM_ID:
        return None
    if rom.read(_item_row(rom, ident) + 24, len(INERT_TAIL)) == INERT_TAIL:
        return None
    owner = _owner(rom)
    if owner is None:
        raise RomError('Tera item requires the shared field callback')
    return owner['field']


def _description_index(ident):
    return 0 if ident == ORB else 2 if ident == STELLAR_SHARD else 1


def _move_saved_orb(previous):
    from .native_compact_item_save import SB1, SB2

    # Save copy has loaded all pockets. Reserve a valid key slot before clearing any source.
    return _assemble([
        ('h', 0xB5F0), *_call(previous), ('ldr', 0, SB2), ('h', 0x6800, 0x30AC, 0x8807),
        ('ldr', 6, ORB), ('ldr', 2, KEY_SLOTS), ('h', 0x2532, 0x2400),
        ('label', 'key'), ('h', 0x8811, 0x42B1), ('b', 0, 'found'),
        ('h', 0x2C00), ('b', 1, 'advance'), ('h', 0x2900), ('b', 1, 'advance'), ('h', 0x0014),
        ('label', 'advance'), ('h', 0x3204, 0x3D01), ('b', 1, 'key'), ('b', 14, 'ready'),
        ('label', 'found'), ('h', 0x0014),
        ('label', 'ready'), ('h', 0x2C00), ('b', 0, 'done'), ('h', 0x0023),
        ('ldr', 0, ORDINARY_SLOTS), ('h', 0x2164, 0x003A), ('bl', 'range'),
        ('ldr', 0, SB1), ('h', 0x6800), ('ldr', 1, PC_SLOTS), ('h', 0x1840, 0x2132, 0x2200),
        ('bl', 'range'), ('label', 'done'), ('h', 0xBDF0),
        ('label', 'range'), ('h', 0xB530),
        ('label', 'slot'), ('h', 0x8804, 0x42B4), ('b', 1, 'next'),
        ('h', 0x8844, 0x4054, 0x2C00), ('b', 0, 'next'),
        ('h', 0x881D, 0x2D00), ('b', 0, 'quantity'), ('h', 0x885D, 0x407D, 0x1964),
        ('label', 'quantity'), ('ldr', 5, MAX_KEY_QUANTITY), ('h', 0x42AC), ('b', 8, 'next'),
        ('h', 0x407C, 0x805C, 0x801E, 0x2400, 0x8042, 0x8004),
        ('label', 'next'), ('h', 0x3004, 0x3901), ('b', 1, 'slot'), ('h', 0xBD30),
        ('label', 'call'), ('h', 0x4718),
    ])


def owns_orb_key_pocket(rom, callback, previous):
    at = callback - GBA_BASE - 1
    code = _move_saved_orb(previous)
    return ((at, at + len(code)) in rom.allocations and rom.read(at, len(code)) == code
            and is_compact(rom) and rom.read(_item_row(rom, ORB) + 24, 3) == bytes((KEY_IMPORTANCE, 0, KEY_POCKET)))


def is_key_orb(rom, ident):
    if ident != ORB or not is_compact(rom) or rom.read(_item_row(rom, ORB) + 26, 1) != bytes((KEY_POCKET,)):
        return False
    from . import native_compact_item_save as save

    start = rom.pointer(save.WRITE_NORMAL) - 1 - len(save._tag())
    code, writes = save.program(GBA_BASE + start)
    return bool(recognized(rom, ORB) and save.orb_callback(rom, start, code, writes))


def validate(project):
    rom = project.rom
    try:
        owner = _owner(rom)
        if owner is None:
            return []
        orb_text = rom.pointer(_item_row(rom, ORB) + 20)
        reflowed = REFLOWED_DESCRIPTIONS[0]
        descriptions = (REFLOWED_DESCRIPTIONS if rom.read(orb_text, len(reflowed)) == reflowed
                        else DESCRIPTIONS)
        for ident in ITEMS:
            row = rom.read(_item_row(rom, ident), ITEM_STRIDE)
            desc = descriptions[_description_index(ident)]
            start = struct.unpack_from('<I', row, 20)[0] - GBA_BASE
            name = NAMES.get(ident)
            prefix = (bytes((KEY_IMPORTANCE, 0, KEY_POCKET)) if is_key_orb(rom, ident) else INERT_TAIL[:3])
            if (row[24:] != prefix + b'\x01' + struct.pack('<I', owner['field']) + INERT_TAIL[8:]
                    or struct.unpack_from('<H', row, 16)[0] != (1000 if ident == ORB else PRICE)
                    or not any(a <= start and start + len(desc) <= b for a, b in rom.allocations)
                    or rom.read(start, len(desc)) != desc
                    or (name is not None and row[:14] != encode_text(name, 14))):
                raise RomError(f'Tera item row differs for item {ident}')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def _shop_inventory(previous):
    return previous[:-2] + struct.pack(f'<{len(ITEMS) + 1}H', *ITEMS, 0)


def _install_shop(project):
    from . import coin_shop
    from .item_numbering import current_id

    rom = project.rom
    coin_shop.authorize(rom)
    coin_shop._check_next86_checkout(rom, installed=True)
    first, second = (site + 1 for site, _, _ in coin_shop.SITES)
    start = rom.pointer(second)
    previous = coin_shop._next86_inventory(current_id(rom, coin_shop.COIN))
    end = start + len(previous)
    if (rom.pointer(first) != start + 2 or (start, end) not in rom.allocations
            or rom.read(start, len(previous)) != previous):
        raise RomError('Tera items require the existing Oldale shop inventory')
    data = rom.data
    for mirror in (GBA_BASE, 0x0A000000, 0x0C000000):
        for target in range(start, end):
            expected = {start: second, start + 2: first}.get(target, -1) if mirror == GBA_BASE else -1
            needle = struct.pack('<I', mirror + target)
            if (data.find(needle) != expected
                    or expected != -1 and data.find(needle, expected + 1) != -1):
                raise RomError('Oldale inventory has another incoming reference')
    if any(not rom.read(coin_shop.CHECKOUT_BITMAP[1] - 1 - (ident >> 3), 1)[0] & (1 << (ident & 7))
           for ident in ITEMS):
        raise RomError('Native shop checkout does not accept every Tera item')
    new = _put(rom, _shop_inventory(previous)) - GBA_BASE
    rom.write_pointer(first, new + 2)
    rom.write_pointer(second, new)
    rom.release(start, end)
    issues = coin_shop.validate(project)
    if issues:
        raise RomError(issues[0]['message'])


def install(project):
    rom = project.rom
    if any(rom.read(_item_row(rom, ident) + 24, len(INERT_TAIL)) != INERT_TAIL for ident in ITEMS):
        raise RomError('Tera items require the reserved inert item rows')
    with rom.transaction('Add persistent Tera Shard assignment and Tera Orb removal'):
        types = _put(rom, TYPE_TABLE)
        text = _put(rom, b''.join(MESSAGES))
        get_type = _put(rom, _get_type())
        selector = _put(rom, _selection(types))
        apply = _put(rom, _apply(get_type, selector))
        display = _put(rom, _display(text))
        choose = _put(rom, _choose(apply, display))
        field = _put(rom, _field(choose) + DIRECTORY.pack(
            MAGIC, get_type, selector, apply, display, choose, types, text)) | 1
        descriptions = [_put(rom, text) for text in DESCRIPTIONS]
        for ident in ITEMS:
            at = _item_row(rom, ident)
            if ident in NAMES:
                rom.write(at, encode_text(NAMES[ident], 14))
            rom.write(at + 16, struct.pack('<H', 1000 if ident == ORB else PRICE))
            rom.write(at + 20, struct.pack('<I', descriptions[_description_index(ident)]))
            rom.write(at + 27, b'\x01' + struct.pack('<I', field))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
        _install_shop(project)
    return _owner(rom) | {'items': ITEMS, 'shard_cost': SHARD_COST, 'box_field': BOX_FIELD,
                          'shop': '古辰镇商店'}


def install_next91_text(project):
    rom = project.rom
    if not _owner(rom):
        raise RomError('Reflowing the Tera item descriptions requires the installed items')
    for ident in ITEMS:
        at = rom.pointer(_item_row(rom, ident) + 20)
        before = DESCRIPTIONS[_description_index(ident)]
        if rom.read(at, len(before)) != before:
            raise RomError('Expected the original next90 Tera item description')
    with rom.transaction('Fit Tera item descriptions in the Bag and shop windows'):
        pointers = [_put(rom, text) for text in REFLOWED_DESCRIPTIONS]
        for ident in ITEMS:
            rom.write_pointer(_item_row(rom, ident) + 20, pointers[_description_index(ident)] - GBA_BASE)
        if (issues := validate(project)):
            raise RomError(issues[0]['message'])
    return {'items': len(ITEMS), 'description_pointers': pointers, 'lines': 2}


def install_next92_orb(project):
    from . import native_compact_item_save as save

    rom = project.rom
    if not _owner(rom) or not save.owns(rom) or is_key_orb(rom, ORB) or validate(project):
        raise RomError('Orb pocket migration requires the original installed Tera items and compact save')
    start = rom.pointer(save.WRITE_NORMAL) - 1 - len(save._tag())
    _, writes = save.program(GBA_BASE + start)
    cell = save.finish_migration_literal(writes)
    previous, = struct.unpack('<I', rom.read(cell, 4))
    with rom.transaction('Move the reusable Tera Orb into Important Items'):
        code = _move_saved_orb(previous)
        callback = _put(rom, code) | 1
        rom.write(cell, struct.pack('<I', callback))
        rom.write(_item_row(rom, ORB) + 24, bytes((KEY_IMPORTANCE, 0, KEY_POCKET)))
        if not save.owns(rom) or validate(project):
            raise RomError('Orb pocket migration did not validate')
    return {'item': ORB, 'pocket': KEY_POCKET, 'save_callback': callback,
            'bytes': len(code), 'capacity': MAX_KEY_QUANTITY}
