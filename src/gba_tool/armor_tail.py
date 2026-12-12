"""Reversible UE55 Armor Tail prototype; reuses the native priority-block path."""
import struct

from .adapters import decode_text
from .rom import GBA_BASE, RomError

SOURCE_SHA256 = '54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc'
ABILITY_ID = 370
QUERY = 0x1d573fe
RECORD = 0x1d57450
QUERY_BEFORE = bytes.fromhex('eef7c1fa')
RECORD_BEFORE = bytes.fromhex('03f022fe')
EXTRA_QUERIES = ((0x1d6ca16, bytes.fromhex('d8f7b5ff')),
                 (0x1d6d478, bytes.fromhex('d8f784fa')))
SIZE = 72


def _bl(at, dest):
    delta = dest - (at + 4)
    if delta % 2 or not -(1 << 22) <= delta < 1 << 22:
        raise RomError('Armor Tail code is outside Thumb BL range')
    return struct.pack('<HH', 0xf000 | ((delta >> 12) & 0x7ff), 0xf800 | ((delta >> 1) & 0x7ff))


def _bl_target(at, data):
    a, b = struct.unpack('<HH', data)
    if a & 0xf800 != 0xf000 or b & 0xf800 != 0xf800:
        raise RomError('Armor Tail hook is not a Thumb BL')
    delta = ((a & 0x7ff) << 12) | ((b & 0x7ff) << 1)
    if delta & (1 << 22):
        delta -= 1 << 23
    return at + 4 + delta


def code(at):
    """Return both position-dependent ARM7 Thumb routines at a 4-byte-aligned address."""
    if at % 4:
        raise RomError('Armor Tail code needs word alignment')
    query = bytearray(struct.pack('<2H', 0xb516, 0x4b08))
    query += _bl(at + len(query), 0x09d5b098)
    query += struct.pack('<7H', 0x1c04, 0x2c00, 0xd105, 0x9900, 0x9a01, 0x4803, 0x4b03)
    query += _bl(at + len(query), 0x09d5b098)
    query += struct.pack('<3HII', 0xbd16, 0x46c0, 0x46c0, ABILITY_ID, 0x09d45985)
    assert len(query) == 40
    record_at = at + len(query)
    record = bytearray(struct.pack('<8H', 0xb510, 0x4c05, 0x0042, 0x5aa2,
                                   0x4c04, 0x42a2, 0xd100, 0x1c11))
    record += _bl(record_at + len(record), 0x09d5b098)
    record += struct.pack('<2HII', 0xbd10, 0x46c0, 0x0203f000, ABILITY_ID)
    assert len(query + record) == SIZE
    return bytes(query + record)


def authorize(rom):
    if rom.sha256 != SOURCE_SHA256:
        raise RomError('Armor Tail requires the verified UE55 source')
    for at, original in ((QUERY, QUERY_BEFORE), (RECORD, RECORD_BEFORE), *EXTRA_QUERIES):
        if rom.source[at:at+4] != original:
            raise RomError('Armor Tail source instructions do not match')
        rom.authorize(at, at+4, 'UE55 Armor Tail native priority path')


def validate(project):
    rom = project.rom
    try:
        a, b = rom.read(QUERY, 4), rom.read(RECORD, 4)
        if a == QUERY_BEFORE and b == RECORD_BEFORE:
            if any(rom.read(offset, 4) != original for offset, original in EXTRA_QUERIES):
                raise RomError('Armor Tail extra query exists without its main hook')
            return []
        at = _bl_target(GBA_BASE + QUERY, a) - GBA_BASE
        record = _bl_target(GBA_BASE + RECORD, b) - GBA_BASE
        if record != at + 40 or not any(start == at and end == at + SIZE for start, end in rom.allocations):
            raise RomError('Armor Tail code is not one complete registered allocation')
        if rom.read(at, SIZE) != code(GBA_BASE + at):
            raise RomError('Armor Tail code differs from its reviewed instructions')
        legacy = all(rom.read(offset, 4) == original for offset, original in EXTRA_QUERIES)
        complete = all(rom.read(offset, 4) == _bl(GBA_BASE + offset, GBA_BASE + at)
                       for offset, _ in EXTRA_QUERIES)
        if not legacy and not complete:
            raise RomError('Armor Tail extra query hooks are partial or invalid')
        if project.ability_addition.record_width != 'added_ids_u16':
            raise RomError('Armor Tail needs the full-width successful-ability record')
        names = project.ability_addition.layout['names']
        if project.adapter.ability_count <= ABILITY_ID or decode_text(rom.read(names + 13 * ABILITY_ID, 13)) != '尾甲':
            raise RomError('Armor Tail ID 370 is missing or names a different ability')
        descriptions = project.ability_addition.layout['descriptions']
        if rom.pointer(descriptions + 4 * ABILITY_ID) != rom.pointer(descriptions + 4 * 219):
            raise RomError('Armor Tail description differs from the reused native ability')
        if legacy:
            return [{'severity': 'warning', 'message': 'Armor Tail: two additional priority queries need upgrade'}]
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Armor Tail: {error}'}]


def install(project):
    rom = project.rom
    if rom.sha256 != SOURCE_SHA256 or rom.read(QUERY, 4) != QUERY_BEFORE or rom.read(RECORD, 4) != RECORD_BEFORE:
        raise RomError('Armor Tail requires untouched priority-block hooks in the verified source')
    if project.ability_addition.record_width != 'added_ids_u16':
        raise RomError('Armor Tail needs the full-width successful-ability record')
    names = project.ability_addition.layout['names']
    if project.adapter.ability_count <= ABILITY_ID or decode_text(rom.read(names + 13 * ABILITY_ID, 13)) != '尾甲':
        raise RomError('Armor Tail ID 370 is missing or names a different ability')
    with rom.transaction('Reuse native priority guard for Armor Tail'):
        lower = max(0, max(RECORD, *(offset for offset, _ in EXTRA_QUERIES)) - (1 << 22) + SIZE)
        upper = min(len(rom.data), QUERY + (1 << 22) - SIZE)
        at = None
        pools = [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges
        for start, end in pools:
            cursor = (max(start, lower) + 3) & ~3
            end = min(end, upper)
            for a, b in sorted(rom.allocations) + [(end, end)]:
                if b <= cursor:
                    continue
                if cursor + SIZE <= min(a, end):
                    at = rom.allocate(SIZE, 4, at=cursor)
                    break
                if cursor < b:
                    cursor = (b + 3) & ~3
            if at is not None:
                break
        if at is None:
            raise RomError('No approved space within Thumb branch reach for Armor Tail')
        data = code(GBA_BASE + at)
        rom.write(at, data)
        rom.write(QUERY, _bl(GBA_BASE + QUERY, GBA_BASE + at))
        rom.write(RECORD, _bl(GBA_BASE + RECORD, GBA_BASE + at + 40))
        for offset, _ in EXTRA_QUERIES:
            rom.write(offset, _bl(GBA_BASE + offset, GBA_BASE + at))
        descriptions = project.ability_addition.layout['descriptions']
        rom.write_pointer(descriptions + 4 * ABILITY_ID, rom.pointer(descriptions + 4 * 219))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return at


def upgrade(project):
    """Add the two native priority queries to a validated legacy installation."""
    rom = project.rom
    issues = validate(project)
    if any(i['severity'] == 'error' for i in issues):
        raise RomError(issues[0]['message'])
    if not issues:
        return False
    at = _bl_target(GBA_BASE + QUERY, rom.read(QUERY, 4))
    with rom.transaction('Extend Armor Tail to native priority queries'):
        for offset, original in EXTRA_QUERIES:
            if rom.read(offset, 4) != original:
                raise RomError('Armor Tail extra query differs from source')
            rom.write(offset, _bl(GBA_BASE + offset, at))
        if validate(project):
            raise RomError('Armor Tail query upgrade failed verification')
    return True
