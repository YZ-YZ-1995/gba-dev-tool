"""Reuse UE55's native Fairy-type held-item damage modifier."""

import struct

from .adapters import decode_text
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

ITEM = 840
EFFECT = 80
DESCRIPTION_ITEM = 585
EVIDENCE = ((0x1D5F4AA, bytes.fromhex('502800d0a8e046e0')),
            (0x1D5F540, bytes.fromhex('172d5ed158e0')))


def recognized(rom, ident):
    if ident != ITEM or rom.sha256 != VERIFIED_SHA256:
        return False
    table = rom.pointer(0xD7490)
    at = table + ITEM * 44
    return (decode_text(rom.read(at, 14)) == '妖精之羽'
            and all(rom.read(start, len(code)) == code and rom.source[start:start + len(code)] == code
                    for start, code in EVIDENCE))


def install(project):
    rom = project.rom
    if not recognized(rom, ITEM):
        raise RomError('Fairy Feather requires the verified item and native type boost')
    at = project.item_addition.offset + ITEM * 44
    if rom.read(at + 18, 2) != b'\0\0':
        raise RomError('Fairy Feather is no longer an inert placeholder')
    source_description = rom.pointer(project.item_addition.offset + DESCRIPTION_ITEM * 44 + 20)
    original = struct.unpack_from('<I', rom.source, 0xFC2C7C + DESCRIPTION_ITEM * 44 + 20)[0] - 0x08000000
    if source_description != original:
        raise RomError('Pixie Plate description differs from the verified original')
    with rom.transaction('Reuse native Fairy-type boost for Fairy Feather'):
        rom.write(at + 18, bytes([EFFECT]))
        rom.write_pointer(at + 20, source_description)
        errors = [issue for issue in project.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError('Fairy Feather validation failed: ' + errors[0]['message'])
    return ITEM


def enable_wild_acquisition(project):
    """Reuse Togetic's empty rare held-item slot for the new item."""
    species = 176
    record = project.adapter.get_record('species', species)
    if (not recognized(project.rom, ITEM)
            or project.adapter.get_record('items', ITEM)['hold_effect'] != EFFECT
            or record['name'].strip() != '波克基古' or record['items'] != [0, 0]):
        raise RomError('Fairy Feather or its wild carrier differs')
    if not any(species in project.wild_encounters._species(row)
               for row in project.wild_encounters._tables.values()):
        raise RomError('Fairy Feather carrier is absent from land encounters')
    with project.rom.transaction('Make Fairy Feather obtainable from wild Togetic'):
        project.adapter.update_record('species', species, {'items': [0, ITEM]})
        if project.adapter.get_record('species', species)['items'] != [0, ITEM]:
            raise RomError('Fairy Feather wild-item readback differs')
    return species
