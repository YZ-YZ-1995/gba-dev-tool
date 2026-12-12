"""Keep new species from changing old Pokédex flags until the dex is expanded."""
import struct

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

CODE = 0x1257952
MASK = 0x1257962
BEFORE = bytes.fromhex('1e4b0d000821040000f0c9fc')
AFTER = bytes.fromhex('0f239b01984223d00d000400')
OLD_MASK, NEW_MASK = bytes.fromhex('ff23'), bytes.fromhex('0723')
# shortcut: new species stay unrecorded until full dex and save expansion.
FIRST, COUNT, SENTINEL = 1200, 120, 960
DEX_TABLE, ROW_SIZE, PLACEHOLDER_FIELDS = 0x1250000, 32, 20
PLACEHOLDER = DEX_TABLE + SENTINEL * ROW_SIZE


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[CODE:CODE + len(BEFORE)] != BEFORE
            or rom.source[MASK:MASK + 2] != OLD_MASK):
        raise RomError('Pokédex alias guard requires the verified native flag routine')
    for start, end in ((CODE, CODE + len(BEFORE)), (MASK, MASK + 2),
                       (PLACEHOLDER, PLACEHOLDER + PLACEHOLDER_FIELDS),
                       (DEX_TABLE + 908 * ROW_SIZE, PLACEHOLDER)):
        if not rom._writable(start, end):
            rom.authorize(start, end, 'UE55 temporary new-species dex alias guard')


def _mapping(rom):
    table = rom.pointer(0x6D4BC)
    if rom.pointer(0x6D448) != table:
        raise RomError('National forward and reverse mapping tables disagree')
    maximum = struct.unpack('<I', rom.read(0x1257F18, 4))[0]
    if maximum != FIRST + COUNT - 1:
        from .native_next103_species import grown_layout
        if grown_layout(rom) is None:
            raise RomError('National reverse lookup capacity differs')
    if not any(a <= table and table + maximum * 2 <= b for a, b in rom.allocations):
        raise RomError('Expanded national mapping table lacks its owned allocation')
    return table


def validate(project):
    rom = project.rom
    try:
        from . import native_dex_entries
        if native_dex_entries.recognize(rom):
            return native_dex_entries.validate(project)
        raw, mask = rom.read(CODE, len(BEFORE)), rom.read(MASK, 2)
        from . import dex_placeholder_dimensions, dex_starter_rows
        if raw == dex_placeholder_dimensions.GUARD or dex_starter_rows.recognize(rom):
            return dex_placeholder_dimensions.validate(project)
        if (raw, mask) == (BEFORE, OLD_MASK):
            return []
        if (raw, mask) != (AFTER, NEW_MASK):
            raise RomError('Pokédex flag guard instructions are incomplete')
        table = _mapping(rom)
        old = rom.read(table, (FIRST - 1) * 2)
        if struct.pack('<H', SENTINEL) in (old[i:i + 2] for i in range(0, len(old), 2)):
            raise RomError('The reserved dex sentinel is used by an old species')
        if rom.read(table + (FIRST - 1) * 2, COUNT * 2) != struct.pack('<H', SENTINEL) * COUNT:
            raise RomError('New species do not all use the guarded dex sentinel')
        row = rom.read(PLACEHOLDER, ROW_SIZE)
        original = rom.source[PLACEHOLDER:PLACEHOLDER + ROW_SIZE]
        generic = rom.source[DEX_TABLE:DEX_TABLE + PLACEHOLDER_FIELDS] + original[PLACEHOLDER_FIELDS:]
        if row not in (original, generic):
            raise RomError('The sentinel Pokédex row is not the verified placeholder')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Pokédex alias guard: {error}'}]


def matches(project):
    rom = project.rom
    from . import dex_placeholder_dimensions, dex_starter_rows
    raw = rom.read(CODE, len(AFTER))
    return ((raw in (AFTER, dex_placeholder_dimensions.GUARD) or dex_starter_rows.recognize(rom))
            and rom.read(MASK, 2) == NEW_MASK and not validate(project))


def install(project):
    rom = project.rom
    authorize(rom)
    table = _mapping(rom)
    if ((rom.read(CODE, len(BEFORE)), rom.read(MASK, 2)) != (BEFORE, OLD_MASK)
            or rom.read(table + (FIRST - 1) * 2, COUNT * 2) != b'\x01\x00' * COUNT):
        raise RomError('The old dex routine or new-species alias mapping differs')
    old = rom.read(table, (FIRST - 1) * 2)
    if struct.pack('<H', SENTINEL) in (old[i:i + 2] for i in range(0, len(old), 2)):
        raise RomError('The reserved dex sentinel is used by an old species')
    with rom.transaction('Guard temporary new-species Pokédex aliases'):
        rom.write(CODE, AFTER)
        rom.write(MASK, NEW_MASK)
        rom.write(table + (FIRST - 1) * 2, struct.pack('<H', SENTINEL) * COUNT)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species': COUNT, 'placeholder_national_number': SENTINEL}


def install_generic_placeholder(project):
    """Use the native unknown entry instead of Bulbasaur's shared placeholder."""
    if not matches(project):
        raise RomError('The complete Pokédex alias guard is required')
    rom = project.rom
    generic = rom.source[DEX_TABLE:DEX_TABLE + PLACEHOLDER_FIELDS]
    with rom.transaction('Use existing unknown Pokédex description for new species'):
        rom.write(PLACEHOLDER, generic)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species': COUNT, 'independent_dex_records': False}
