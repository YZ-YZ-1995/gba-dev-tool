"""Add four early-game species through a private copy of Route 102's grass table."""
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

INFO = 0x55084C
PAYLOAD = 0x55081C
OTHER_REFERENCE = 0x1650850
HEADER_REFERENCE = 0xE17D68
PLACEMENTS = ((2, 1209), (7, 1200), (8, 1203), (11, 1206))


def expected_payload(source):
    result = bytearray(source[PAYLOAD:PAYLOAD + 48])
    for slot, species in PLACEMENTS:
        struct.pack_into('<H', result, slot * 4 + 2, species)
    return bytes(result)


def authorize(rom):
    source = rom.source
    target = struct.pack('<I', GBA_BASE + PAYLOAD)
    if (rom.sha256 != VERIFIED_SHA256 or source[HEADER_REFERENCE:HEADER_REFERENCE + 4] != struct.pack('<I', GBA_BASE + INFO)
            or source[INFO + 4:INFO + 8] != target or source[OTHER_REFERENCE:OTHER_REFERENCE + 4] != target):
        raise RomError('Route 102 encounter source differs')
    refs, offset = [], -1
    while (offset := source.find(target, offset + 1)) >= 0:
        refs.append(offset)
    if refs != [INFO + 4, OTHER_REFERENCE]:
        raise RomError('Route 102 encounter payload references differ')
    rom.authorize(INFO + 4, INFO + 8, 'Route 102 private encounter pointer')


def validate(rom):
    try:
        if rom.pointer(OTHER_REFERENCE) != PAYLOAD or rom.read(PAYLOAD, 48) != rom.source[PAYLOAD:PAYLOAD + 48]:
            raise RomError('Shared source encounter table or its other reference changed')
        pointer = rom.pointer(INFO + 4)
        if pointer == PAYLOAD:
            return []
        if (pointer, pointer + 48) not in rom.allocations or rom.read(pointer, 48) != expected_payload(rom.source):
            raise RomError('Route 102 private encounter table differs')
        return []
    except (RomError, ValueError, struct.error) as exc:
        return [{'severity': 'error', 'message': 'Route 102 encounters: ' + str(exc)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.pointer(INFO + 4) != PAYLOAD or validate(rom):
        raise RomError('Route 102 encounter table is already changed')
    if project.wild_encounters._native_maximum() < max(species for _, species in PLACEMENTS):
        raise RomError('Route 102 encounter species are not enabled')
    original = [row[2] for row in struct.iter_unpack('<BBH', rom.read(PAYLOAD, 48))]
    changed = [row[2] for row in struct.iter_unpack('<BBH', expected_payload(rom.source))]
    if not set(original) <= set(changed):
        raise RomError('Route 102 edit would remove an original species')
    with rom.transaction('Add four species to Route 102 grass'):
        at = rom.allocate(48, 4)
        rom.write(at, expected_payload(rom.source))
        rom.write_pointer(INFO + 4, at)
        issues = project.wild_encounters.validate()
        if issues:
            raise RomError(issues[0]['message'])
    return {'map': [0, 17], 'table': at, 'species': [species for _, species in PLACEMENTS],
            'other_reference': OTHER_REFERENCE, 'original_species_preserved': True,
            'levels_preserved': True, 'natural_reachability_verified': False}
