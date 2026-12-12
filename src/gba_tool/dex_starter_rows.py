"""Use two additional native Pokédex placeholders while protecting old flags."""
import struct

from . import dex_alias_guard as guard, dex_placeholder_dimensions as dimensions, dragonize
from .adapters import encode_text
from .rom import GBA_BASE, RomError

FIRST, LAST = 906, 907
SIZE = 28
# https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon.csv
HEIGHT_WEIGHT = ((4, 41), (9, 122))


def code():
    # shortcut: new entries remain unrecorded until dex and save expansion.
    return struct.pack('<12HI', 0x23e3, 0x009b, 0x3b02, 0x4298, 0xd203,
                       0x000d, 0x0004, 0x4b02, 0x4718, 0x2000, 0xbd70,
                       0x46c0, 0x0925795f)


def hook(target):
    return struct.pack('<3HIH', 0x4b01, 0x4718, 0x46c0, target | 1, 0x46c0)


def recognize(rom):
    raw = rom.read(guard.CODE, 12)
    try:
        target = struct.unpack_from('<I', raw, 6)[0] - GBA_BASE - 1
        return (raw == hook(GBA_BASE + target) and (target, target + SIZE) in rom.allocations
                and rom.read(target, SIZE) == code())
    except (RomError, struct.error):
        return False


def row(rom, number):
    pos = guard.DEX_TABLE + number * guard.ROW_SIZE
    data = bytearray(rom.source[pos:pos + guard.ROW_SIZE])
    data[:guard.PLACEHOLDER_FIELDS] = rom.source[guard.DEX_TABLE:guard.DEX_TABLE + guard.PLACEHOLDER_FIELDS]
    data[:12] = encode_text('草猫').ljust(12, b'\0')
    struct.pack_into('<HH', data, 12, *HEIGHT_WEIGHT[number - FIRST])
    return bytes(data)


def authorize(rom):
    guard.authorize(rom)
    first = guard.DEX_TABLE + FIRST * guard.ROW_SIZE
    end = guard.DEX_TABLE + (LAST + 1) * guard.ROW_SIZE
    for pos in range(first, end, guard.ROW_SIZE):
        if rom.source[pos:pos + guard.ROW_SIZE] != rom.source[guard.PLACEHOLDER:guard.PLACEHOLDER + guard.ROW_SIZE]:
            raise RomError('Starter dex rows are not the verified native placeholders')
    if not rom._writable(first, end):
        rom.authorize(first, end, 'UE55 starter Pokédex placeholder rows')


def install(project):
    rom = project.rom
    authorize(rom)
    if dimensions.validate(project) or rom.read(guard.CODE, 12) != dimensions.GUARD:
        raise RomError('The existing complete temporary dex data is required')
    table = guard._mapping(rom)
    old = struct.unpack('<1199H', rom.read(table, 1199 * 2))
    if any(n >= FIRST for n in old):
        raise RomError('An existing species uses national number 906 or later')
    for number in (FIRST, LAST):
        pos = guard.DEX_TABLE + number * guard.ROW_SIZE
        if rom.read(pos, guard.ROW_SIZE) != rom.source[pos:pos + guard.ROW_SIZE]:
            raise RomError('Starter Pokédex placeholder is already occupied')
    with rom.transaction('Use native starter Pokédex rows'):
        at = dragonize._allocate_best(rom, SIZE, 0, len(rom.data))
        rom.write(at, code())
        rom.write(guard.CODE, hook(GBA_BASE + at))
        for number in (FIRST, LAST):
            rom.write(table + (guard.FIRST + number - FIRST - 1) * 2, struct.pack('<H', number))
            rom.write(guard.DEX_TABLE + number * guard.ROW_SIZE, row(rom, number))
        issues = dimensions.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species': 2, 'national_numbers': (FIRST, LAST), 'helper': at,
            'independent_dex_records': False}
