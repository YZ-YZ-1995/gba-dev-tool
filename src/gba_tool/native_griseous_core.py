"""Add Griseous Core to the original held-form table and Giratina power case."""

import hashlib
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import ICON_REFERENCES, ICON_TABLE, ITEM_STRIDE, ITEM_TABLE, item_layout
from .resources import ResourceError, _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


ITEM, ORB, DEPRECATED = 779, 645, 513
ALTERED, ORIGIN = 540, 898
EFFECT = 73
NAME = '大白金宝玉'
DESCRIPTION = '骑拉帝纳携带后变为起源形态，{换行}提升幽灵和龙属性的招式威力。'

FORM_ROW = 0x1E0FDA0
FORM_SLOT = FORM_ROW + 6
FORM_BEFORE = struct.pack('<4H', ORIGIN, ALTERED, ORB, 0xFFF)
FORM_AFTER = struct.pack('<4H', ORIGIN, ALTERED, ORB, ITEM)
POWER = 0x1D5F524
POWER_BEFORE = bytes.fromhex('072d01d0102d6ad1')
MONS = 0x02024084
# The unmodified join points load the existing 1.2 multiplier or leave power alone.
BOOST, UNCHANGED = 0x09D5F5F9, 0x09D5F603
ICON_PAIR = bytes.fromhex('b04f2009b0502009')
ICON_STREAMS = (
    (0x1204FB0, 239, 288, '16aee4bb9aa3e97400407c771bf5a1ac809c2ff8ccb082b9186586c72d1beae8'),
    (0x12050B0, 36, 32, '381b00c84e659cf519e52c56c9ef63420876ed424617a0a4fe212be17b774271'),
)
DEPENDENCIES = (
    (0x6B040, 0x6B064, '6074dc9b7843fb32c9d287563e5784533cdca5297bfa1138781ee2d237e0626b'),
    (0x181E820, 0x181E8A4, '37f2b3c08c52afcaf3596ef7f47ce8b49c245e7e28f2192a4d1f47fa60ee03f0'),
    (0x1E0FC70, 0x1E0FDD8, '1d2f9ede401d3f1e68945247ad443530dd6bb2427ea07c61ed6c5e453db7b698'),
    (0x1D5F464, 0x1D5F468, 'c4db18d7e07824c96c90512c21bcd673f29ad2436b178b95e025b5796cc746cc'),
    (POWER, 0x1D5F540, '5b9cddc4f8bab937886f8ad8fa48ef01b012c5f6599bee1afd961a5d2c8d93a3'),
    (0x1D5F5F8, 0x1D5F60C, '3ea22368a5e31887a8fc7107b1443223a156724784659ed1ec5c8eec744e7808'),
)


def _program():
    return _assemble([
        ('h', 0x2D07), ('b', 0, 'species'), ('h', 0x2D10), ('b', 1, 'unchanged'),
        ('label', 'species'),
        # The native power calculation keeps the attacking battler at sp+0xc.
        ('h', 0x2258, 0x9903, 0x4351), ('ldr', 3, MONS), ('h', 0x5ACA),
        ('ldr', 3, ALTERED), ('h', 0x429A), ('b', 0, 'boost'),
        ('ldr', 3, ORIGIN), ('h', 0x429A), ('b', 1, 'unchanged'),
        ('label', 'boost'), ('ldr', 3, BOOST), ('h', 0x4718),
        ('label', 'unchanged'), ('ldr', 3, UNCHANGED), ('h', 0x4718),
    ])


def _hook(entry):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + entry + 1)


def _source_row(rom, item):
    start = ITEM_TABLE + item * ITEM_STRIDE
    return rom.source[start:start + ITEM_STRIDE]


def _item_and_icon(rom):
    table, count = item_layout(rom)
    icon = rom.pointer(ICON_REFERENCES[0])
    if (not count or any(rom.pointer(at) != icon for at in ICON_REFERENCES)
            or not any(a == table and b >= table + (800 + count) * ITEM_STRIDE for a, b in rom.allocations)
            or not any(a == icon and b >= icon + (800 + count) * 8 for a, b in rom.allocations)):
        raise RomError('Griseous Core requires the complete native item and icon tables')
    for item in (ORB, DEPRECATED):
        if rom.read(table + item * ITEM_STRIDE, ITEM_STRIDE) != _source_row(rom, item):
            raise RomError('The existing Griseous Orb or retired item differs')
    if rom.read(icon + ORB * 8, 8) != ICON_PAIR or rom.source[ICON_TABLE + ORB * 8:ICON_TABLE + ORB * 8 + 8] != ICON_PAIR:
        raise RomError('The native Griseous Orb icon pair differs')
    return table + ITEM * ITEM_STRIDE, icon + ITEM * 8


def _dependencies(rom, installed):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Griseous Core requires the verified native source')
    for start, end, digest in DEPENDENCIES:
        source = rom.source[start:end]
        current = bytearray(rom.read(start, end - start))
        if installed and start <= FORM_SLOT < end:
            current[FORM_SLOT - start:FORM_SLOT - start + 2] = FORM_BEFORE[-2:]
        if installed and start == POWER:
            current[:len(POWER_BEFORE)] = POWER_BEFORE
        if hashlib.sha256(source).hexdigest() != digest or current != source:
            raise RomError(f'Griseous Core native dependency differs at {start:#x}')


def _icon_payloads(rom):
    for at, size, decoded_size, digest in ICON_STREAMS:
        data = rom.read(at, size)
        decoded, consumed = _decode_lz77(data, 288)
        if (len(decoded) != decoded_size or consumed != size or data != rom.source[at:at + size]
                or hashlib.sha256(data).hexdigest() != digest):
            raise RomError('Griseous Core requires the verified native icon and palette streams')


def _row(rom, text):
    row = bytearray(_source_row(rom, ITEM))
    row[:14] = encode_text(NAME, 14)
    row[18] = EFFECT
    struct.pack_into('<I', row, 20, GBA_BASE + text)
    return bytes(row)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[FORM_ROW:FORM_ROW + 8] != FORM_BEFORE
            or rom.source[POWER:POWER + 8] != POWER_BEFORE
            or struct.unpack_from('<H', _source_row(rom, ITEM), 14)[0] != ITEM):
        raise RomError('Griseous Core requires the original reserved row and Giratina form table')
    for start, size in ((FORM_SLOT, 2), (POWER, len(POWER_BEFORE))):
        if not rom._writable(start, start + size):
            rom.authorize(start, start + size, 'Verified native Giratina held form and power')


def _owner(rom):
    from .item_panel_descriptions import matches_replacement

    _dependencies(rom, True)
    row, icon = _item_and_icon(rom)
    entry = rom.pointer(POWER + 4) - 1
    text = rom.pointer(row + 20)
    code, desc = _program(), encode_text(DESCRIPTION)
    if ((entry, entry + len(code)) not in rom.allocations or rom.read(entry, len(code)) != code
            or (text, text + len(desc)) not in rom.allocations
            or (rom.read(text, len(desc)) != desc and not matches_replacement(rom, ITEM, text, desc))
            or rom.read(POWER, len(POWER_BEFORE)) != _hook(entry)
            or rom.read(FORM_ROW, 8) != FORM_AFTER
            or rom.read(row, ITEM_STRIDE) != _row(rom, text)
            or rom.read(icon, 8) != ICON_PAIR):
        raise RomError('The Griseous Core identity, held-form row, icon or power owner differs')
    _icon_payloads(rom)
    return entry, text


def approved_icon_pair(rom):
    try:
        _owner(rom)
        return ICON_PAIR
    except (RomError, ResourceError, OSError, ValueError, struct.error):
        return None


def validate(project):
    rom = project.rom
    try:
        if rom.read(POWER, len(POWER_BEFORE)) == POWER_BEFORE and rom.read(FORM_ROW, 8) == FORM_BEFORE:
            table, _ = item_layout(rom)
            if rom.read(table + ITEM * ITEM_STRIDE, ITEM_STRIDE) == _source_row(rom, ITEM):
                return []
        _owner(rom)
        return []
    except (RomError, ResourceError, OSError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Griseous Core: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom, False)
    row, icon = _item_and_icon(rom)
    source_icon = rom.source[ICON_TABLE + ITEM * 8:ICON_TABLE + ITEM * 8 + 8]
    if rom.read(row, ITEM_STRIDE) != _source_row(rom, ITEM) or rom.read(icon, 8) != source_icon:
        raise RomError('The reserved Griseous Core item and icon rows have already changed')
    _icon_payloads(rom)

    code, desc = _program(), encode_text(DESCRIPTION)
    with rom.transaction('Enable Griseous Core through the native Giratina held-form table'):
        entry = _allocate_best(rom, len(code), 0, len(rom.data))
        text = _allocate_best(rom, len(desc), 0, len(rom.data))
        rom.write(entry, code)
        rom.write(text, desc)
        rom.write(row, _row(rom, text))
        rom.write(icon, ICON_PAIR)
        rom.write(FORM_SLOT, FORM_AFTER[-2:])
        rom.write(POWER, _hook(entry))
        _owner(rom)
    return {'item': ITEM, 'legacy_orb': ORB, 'held_effect': EFFECT, 'power_percent': 120,
            'species': [ALTERED, ORIGIN], 'form_slot': FORM_SLOT, 'power_hook': POWER,
            'entry': entry, 'description': text, 'bytes': len(code) + len(desc), 'icon_reused': ORB}
