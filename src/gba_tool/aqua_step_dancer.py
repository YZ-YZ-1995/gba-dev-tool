"""Add Aqua Step to the original move-end dance membership list."""
import struct

from . import native_ice_spinner
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE = 959
TABLE = 0x1D7417A
REFERENCE = 0x1D550E0
DESTINATION = 0x1D88D44
ORIGINAL = struct.pack('<11H', 297, 552, 349, 461, 80, 649, 483, 14, 298, 916, 65535)
EXTENDED = ORIGINAL[:-2] + struct.pack('<2H', MOVE, 65535)
PATH = bytes.fromhex('2849308809f0fdff00280cd00720204b1968ff310b7d034205d12a7801320240834313430b75')
ROW = bytes.fromhex('04500b640a64000033130009')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[TABLE:TABLE + len(ORIGINAL)] != ORIGINAL
            or rom.source[0x1D5503E:0x1D55064] != PATH
            or struct.unpack_from('<I', rom.source, REFERENCE)[0] != GBA_BASE + TABLE):
        raise RomError('Aqua Step requires the verified native dance list and move-end path')
    if not rom._writable(REFERENCE, REFERENCE + 4):
        rom.authorize(REFERENCE, REFERENCE + 4, 'UE55 dance list reference')


def validate(project):
    rom = project.rom
    if rom.pointer(REFERENCE) == TABLE:
        return []
    try:
        authorize(rom)
        if (rom.pointer(REFERENCE) != DESTINATION
                or (DESTINATION, DESTINATION + len(EXTENDED)) not in rom.allocations
                or rom.read(DESTINATION, len(EXTENDED)) != EXTENDED
                or rom.read(0x1D5503E, len(PATH)) != PATH
                or rom.read(rom.pointer(0x1CC) + MOVE * 12, 12) != ROW
                or project.adapter.get_record('moves', MOVE)['name'].strip() != '流水旋舞'
                or native_ice_spinner.validate(project)):
            raise RomError('dance list, native path or Aqua Step differs')
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Aqua Step dance list: ' + str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if (rom.pointer(REFERENCE) != TABLE or rom.read(TABLE, len(ORIGINAL)) != ORIGINAL
            or rom.read(rom.pointer(0x1CC) + MOVE * 12, 12) != ROW
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '流水旋舞'
            or native_ice_spinner.validate(project)
            or not native_ice_spinner.approved_references(rom)
            or rom.read(DESTINATION, len(EXTENDED)) != b'\xff' * len(EXTENDED)
            or any(struct.pack('<I', base + DESTINATION) in rom.data
                   for base in (0x08000000, 0x0A000000, 0x0C000000))):
        raise RomError('Aqua Step dance list or destination differs')
    with rom.transaction('Add Aqua Step to the native dance list'):
        rom.allocate(len(EXTENDED), 4, at=DESTINATION)
        rom.write(DESTINATION, EXTENDED)
        rom.write_pointer(REFERENCE, DESTINATION)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'list': DESTINATION, 'preserved_dance_moves': 10}
