"""Allow the stock TM and tutor reader to reach all expanded species rows."""

import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .species_native_limits import LIMITS


SITE = 0xFD7C7C
BEFORE = bytes.fromhex('9624e400844222d3')
# CMP/BLS rejects ID 1320 or above. The preceding native check still rejects 412.
AFTER = bytes.fromhex('a524e400844222d9')
OLD_MAX, SPECIES_COUNT, ROW_SIZE = 1200, 1320, 16
TABLES = {'tm': (0xFD7D14, 0x06E0B0, 128), 'tutor': (0xFD7CFC, 0x1B2390, 127)}
CODE_CONTEXT = ((0xFD7C70, SITE), (SITE + len(BEFORE), 0xFD7CD4),
                (0xFD7CDC, 0xFD7D18), (0xFD7D20, 0xFD7D36))


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + len(BEFORE)] != BEFORE:
        raise RomError('Stock teaching bound requires the verified native reader')
    for index in range(len(BEFORE)):
        if not rom._writable(SITE + index, SITE + index + 1):
            rom.authorize(SITE + index, SITE + index + 1, 'Native teaching species bound')


def _check_tables(project):
    rom, adapter = project.rom, project.adapter
    from .native_next103_species import grown_layout
    count = adapter.species_count
    if ((count != SPECIES_COUNT and grown_layout(rom) is None)
            or any(rom.read(at, 4) != struct.pack('<I', count - 1) for at in LIMITS)):
        raise RomError('Stock teaching bound requires the complete expanded species range')
    for start, end in CODE_CONTEXT:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Stock teaching caller or reader differs at {start:#x}')
    pointers = {}
    for kind, (literal, cell, _) in TABLES.items():
        start = adapter.species_offset(kind)
        if (rom.read(literal, 4) != struct.pack('<I', GBA_BASE + cell) or rom.pointer(cell) != start
                or (start, start + count * ROW_SIZE) not in rom.allocations):
            raise RomError(f'Stock {kind} reader does not use the complete expanded table')
        pointers[kind] = start
    if len(set(pointers.values())) != len(TABLES):
        raise RomError('Stock teaching table roots overlap')
    return pointers


def validate(project):
    rom = project.rom
    try:
        current = rom.read(SITE, len(BEFORE))
        if current == BEFORE and project.adapter.species_count <= SPECIES_COUNT:
            return []
        if project.adapter.species_count > SPECIES_COUNT:
            if current[:4] != bytes.fromhex('004c2047'):
                raise RomError('Stock teaching bound has no native expanded count reader')
            start = rom.pointer(SITE + 4) - 1
            code = _expanded_code()
            if (start % 4 or (start, start + len(code)) not in rom.allocations
                    or rom.read(start, len(code)) != code):
                raise RomError('Stock teaching bound has no verified count reader allocation')
        elif current != AFTER:
            raise RomError('Stock teaching bound is incomplete')
        _check_tables(project)
    except (RomError, KeyError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Native teaching bound: {error}'}]
    return []


def _expanded_code():
    from .wind_abilities import _assemble
    return _assemble([
        ('ldr', 4, GBA_BASE + 0x1D00210),
        ('h', 0x6824, 0x4284, 0xB418),  # ldr r4,[r4]; cmp r4,r0; push {r3,r4}
        ('b', 9, 'reject'),              # unsigned species >= count
        ('ldr', 3, GBA_BASE + 0xFD7C85),
        ('b', 14, 'return'),
        ('label', 'reject'),
        ('ldr', 3, GBA_BASE + 0xFD7CCB),
        ('label', 'return'),
        ('h', 0x9301, 0xBD08),           # str r3,[sp,#4]; pop {r3,pc}
    ])


def install_expanded(project):
    """Bind TM/tutor input to the existing verified engine species count."""
    from .native_next103_species import FIRST_ID, allocate_asset
    rom = project.rom
    authorize(rom)
    if rom.read(SITE, len(AFTER)) not in (BEFORE, AFTER) or project.adapter.species_count <= FIRST_ID:
        raise RomError('Next103 teaching expansion requires the verified stock teaching reader')
    _check_tables(project)
    payload = _expanded_code()
    with rom.transaction('Use the native species count for Stock TM and tutor compatibility'):
        start = allocate_asset(project, len(payload), count=project.adapter.species_count - FIRST_ID)
        rom.write(start, payload)
        rom.write(SITE, struct.pack('<HHI', 0x4C00, 0x4720, GBA_BASE + start + 1))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(SITE, len(BEFORE)) != BEFORE or project.adapter.species_count != SPECIES_COUNT:
        raise RomError('Original stock teaching bound is required')
    tables = _check_tables(project)
    enabled = {}
    for kind, start in tables.items():
        rows = rom.read(start + (OLD_MAX + 1) * ROW_SIZE, (SPECIES_COUNT - OLD_MAX - 1) * ROW_SIZE)
        width = (1 << TABLES[kind][2]) - 1
        enabled[kind] = sum((int.from_bytes(rows[i:i + ROW_SIZE], 'little') & width).bit_count()
                            for i in range(0, len(rows), ROW_SIZE))
    with rom.transaction('Enable the full species range in stock TM and tutor menus'):
        for index, byte in enumerate(AFTER):
            if byte != BEFORE[index]:
                rom.write(SITE + index, bytes([byte]))
    return {'old_maximum': OLD_MAX, 'new_maximum': SPECIES_COUNT - 1, 'newly_reachable_slots': enabled,
            'changed_bytes': 2, 'allocated_bytes': 0}
