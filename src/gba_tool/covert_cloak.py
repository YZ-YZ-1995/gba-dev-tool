"""Reuse native Shield Dust checks and held-item suppression for Covert Cloak."""
import struct

from .adapters import decode_text, encode_text
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_owned

ITEM, EFFECT = 838, 220
HOOK = 0x1D61904
BEFORE = bytes.fromhex('f8b50a4f3c783970')
DESCRIPTION = '防止受到招式的追加效果。'


def code():
    words = [0xB507, 0x2A13, 0xD109, 0x2101, 0, 0, 0, 0x28DC,
             0xD103, 0xBC07, 0xBC08, 0x2001, 0x4718,
             0xBC07, 0xBC08, 0x469E, 0xB5F8, 0, 0x783C, 0x7039,
             0, 0x4718, 0x4718, 0x46C0]
    words[5:7] = struct.unpack('<HH', _bl(10, 44))
    result = bytearray(struct.pack('<24H', *words))
    for index, reg, value in ((4, 3, 0x09D686A5), (17, 7, 0x0202420B),
                              (20, 3, 0x09D6190D)):
        offset = len(result) - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', result, index * 2, 0x4800 | reg << 8 | offset // 4)
        result.extend(struct.pack('<I', value))
    return bytes(result)


def hook(target):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE:
        raise RomError('Covert Cloak requires the verified native ability check')
    if not rom._writable(HOOK, HOOK + 8):
        rom.authorize(HOOK, HOOK + 8, 'UE55 Covert Cloak secondary-effect checks')


def recognized(rom, ident):
    if ident != ITEM or rom.sha256 != VERIFIED_SHA256:
        return False
    try:
        raw = rom.read(HOOK, 8)
        if raw[:4] != bytes.fromhex('004b1847'):
            return False
        target = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
        payload = code()
        table = rom.pointer(0xD7490)
        return ((target, target + len(payload)) in rom.allocations
                and rom.read(target, len(payload)) == payload
                and decode_text(rom.read(table + ITEM * 44, 14)) == '密探斗篷')
    except (RomError, struct.error):
        return False


def validate(project):
    rom = project.rom
    try:
        if rom.read(HOOK, 8) == BEFORE:
            return []
        if not recognized(rom, ITEM):
            raise RomError('Covert Cloak code or item identity differs')
        table = project.item_addition.offset
        if rom.read(table + ITEM * 44 + 18, 2) != bytes((EFFECT, 0)):
            raise RomError('Covert Cloak hold effect differs')
        for ident in range(800 + project.item_addition.new_id_count):
            if ident != ITEM and rom.read(table + ident * 44 + 18, 1) == bytes((EFFECT,)):
                raise RomError('Covert Cloak hold effect is used by another item')
        text = rom.pointer(table + ITEM * 44 + 20)
        description = encode_text(DESCRIPTION)
        if not matches_owned(rom, ITEM, text, description):
            raise RomError('Covert Cloak description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Covert Cloak: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    table = project.item_addition.offset
    row = table + ITEM * 44
    if (rom.read(HOOK, 8) != BEFORE or decode_text(rom.read(row, 14)) != '密探斗篷'
            or rom.read(row + 18, 2) != b'\0\0'):
        raise RomError('Covert Cloak requires its untouched inert placeholder')
    if any(rom.read(table + ident * 44 + 18, 1) == bytes((EFFECT,))
           for ident in range(800 + project.item_addition.new_id_count)):
        raise RomError('Covert Cloak hold effect is already in use')
    with rom.transaction('Reuse Shield Dust checks for Covert Cloak'):
        payload, description = code(), encode_text(DESCRIPTION)
        target = rom.allocate(len(payload), 4)
        text = rom.allocate(len(description))
        rom.write(target, payload)
        rom.write(text, description)
        rom.write(HOOK, hook(target))
        rom.write(row + 18, bytes((EFFECT,)))
        rom.write_pointer(row + 20, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': target, 'bytes': len(payload) + len(description), 'item': ITEM}


def install_acquisition(project):
    """Place the item in Murkrow's empty rare held-item slot."""
    species = 198
    record = project.adapter.get_record('species', species)
    items = record['items']
    if (not recognized(project.rom, ITEM)
            or project.adapter.get_record('items', ITEM)['hold_effect'] != EFFECT
            or record['name'].strip() != '黑暗鸦' or items[1] != 0):
        raise RomError('Covert Cloak or Murkrow rare item slot differs')
    if not any(species in project.wild_encounters._species(row)
               for row in project.wild_encounters._tables.values()):
        raise RomError('Murkrow has no existing land encounter')
    with project.rom.transaction('Add Covert Cloak to wild Murkrow'):
        project.adapter.update_record('species', species, {'items': [items[0], ITEM]})
        if project.adapter.get_record('species', species)['items'] != [items[0], ITEM]:
            raise RomError('Covert Cloak wild-item readback differs')
    return species
