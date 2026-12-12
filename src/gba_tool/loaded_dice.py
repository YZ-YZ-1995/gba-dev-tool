"""Reuse the native 2–5 hit count path for Loaded Dice.

Triple Kick, Triple Axel and Population Bomb have separate hit/accuracy scripts and
are not covered by this implementation.
"""
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_owned
from .thermal_exchange import veneer

ITEM, EFFECT = 839, 222
HOOK = 0x1D539F6
BEFORE = bytes.fromhex('03263040')
TARGET = 0xAEEE54
TEXT = 0x15DC2DC
DESCRIPTION = '部分连续招式打出四到五次。'


def entry():
    words = [0xbc08, 0x46c0, 0xb40f, 0x7830, 0x2101, 0x4b09, 0, 0,
             0x28de, 0xd106, 0xbc0f, 0x2201, 0x4010, 0x3004, 0x7028,
             0x4b05, 0x4718, 0xbc0f, 0x2603, 0x4030, 0x4b03, 0x4718,
             0x4718, 0x46c0]
    words[6:8] = struct.unpack('<HH', _bl(12, 44))
    return struct.pack('<24H3I', *words, 0x09d686a5, 0x09d53a0b, 0x09d539fb)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+4] != BEFORE:
        raise RomError('Loaded Dice requires the verified native multihit path')
    rom.authorize(HOOK, HOOK+4, 'UE55 multihit random count')


def code_reference(rom):
    """Return the one reviewed map-tail literal site, or None."""
    try:
        near = _bl_target(GBA_BASE + HOOK, rom.read(HOOK, 4)) - GBA_BASE
        payload = entry()
        if ((TARGET, TARGET+len(payload)) not in rom.allocations
                or (near, near+12) not in rom.allocations
                or rom.read(TARGET, len(payload)) != payload
                or rom.read(near, 12) != veneer(GBA_BASE + TARGET)):
            return None
        return near+8
    except (RomError, ValueError, struct.error):
        return None


def recognized(rom, ident):
    if ident != ITEM or rom.sha256 != VERIFIED_SHA256 or code_reference(rom) is None:
        return False
    try:
        table = rom.pointer(0xD7490)
        return decode_text(rom.read(table+ITEM*44, 14)) == '机变骰子'
    except (RomError, ValueError, struct.error):
        return False


def validate(project):
    rom = project.rom
    try:
        if rom.read(HOOK, 4) == BEFORE:
            return []
        if (rom.read(0x1D539B0, HOOK-0x1D539B0) != rom.source[0x1D539B0:HOOK]
                or rom.read(HOOK+4, 0x1D53A12-HOOK-4) != rom.source[HOOK+4:0x1D53A12]):
            raise RomError('Native multihit path changed outside its hook')
        if not recognized(rom, ITEM):
            raise RomError('Loaded Dice code or item identity differs')
        row = project.item_addition.offset + ITEM*44
        if rom.read(row+18, 2) != bytes((EFFECT, 0)):
            raise RomError('Loaded Dice hold effect differs')
        if any(rom.read(project.item_addition.offset+ident*44+18, 1) == bytes((EFFECT,))
               for ident in range(800+project.item_addition.new_id_count) if ident != ITEM):
            raise RomError('Loaded Dice hold effect is used by another item')
        description = encode_text(DESCRIPTION)
        if rom.pointer(row+20) != TEXT or not matches_owned(rom, ITEM, TEXT, description):
            raise RomError('Loaded Dice description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Loaded Dice: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    row = project.item_addition.offset + ITEM*44
    if (rom.read(HOOK, 4) != BEFORE or decode_text(rom.read(row, 14)) != '机变骰子'
            or rom.read(row+18, 2) != b'\0\0'):
        raise RomError('Loaded Dice requires its untouched placeholder')
    if any(rom.read(project.item_addition.offset+ident*44+18, 1) == bytes((EFFECT,))
           for ident in range(800+project.item_addition.new_id_count)):
        raise RomError('Loaded Dice hold effect is already in use')
    with rom.transaction('Reuse native 2–5 hit count for Loaded Dice'):
        payload = entry()
        description = encode_text(DESCRIPTION)
        # shortcut: use only reviewed map and sprite tails; add other pools after pointer review.
        rom.allocate(len(payload), 4, at=TARGET)
        rom.allocate(len(description), 4, at=TEXT)
        near = _allocate_best(rom, 12, HOOK+4-(1<<22), HOOK+4+(1<<22))
        rom.write(TARGET, payload)
        rom.write(TEXT, description)
        rom.write(near, veneer(GBA_BASE+TARGET))
        rom.write(HOOK, _bl(GBA_BASE+HOOK, GBA_BASE+near))
        rom.write(row+18, bytes((EFFECT,)))
        rom.write_pointer(row+20, TEXT)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return near, TARGET, TEXT


def install_acquisition(project):
    """Place the item in Tandemaus's empty rare held-item slot."""
    species = 1218
    record = project.adapter.get_record('species', species)
    items = record['items']
    if (not recognized(project.rom, ITEM)
            or project.adapter.get_record('items', ITEM)['hold_effect'] != EFFECT
            or record['name'].strip() != '一对鼠' or items[1] != 0):
        raise RomError('Loaded Dice or Tandemaus rare item slot differs')
    if not any(species in project.wild_encounters._species(row)
               for row in project.wild_encounters._tables.values()):
        raise RomError('Tandemaus has no existing land encounter')
    with project.rom.transaction('Add Loaded Dice to wild Tandemaus'):
        project.adapter.update_record('species', species, {'items': [items[0], ITEM]})
        if project.adapter.get_record('species', species)['items'] != [items[0], ITEM]:
            raise RomError('Loaded Dice wild-item readback differs')
    return species
