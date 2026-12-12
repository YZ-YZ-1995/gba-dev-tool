"""Add Paldean species to existing Hoenn Surf encounters."""

from dataclasses import dataclass
from functools import lru_cache
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .word_scan import word_sites


@dataclass(frozen=True)
class SurfSlot:
    route: int
    header_ref: int
    info: int
    table: int
    mirror_header_ref: int
    mirror_table_ref: int
    slot: int
    stock: int
    species: int
    name: str
    town: tuple[int, str] | None = None

    @property
    def field(self):
        return self.table + self.slot * 4 + 2

    @property
    def area(self):
        return (0, self.town[0] if self.town else self.route - 85)

    @property
    def location(self):
        return self.town[1] if self.town else f'Route {self.route}'


SLOTS = (
    SurfSlot(110, 0xE17DBC, 0x550A40, 0x550A2C, 0x19C1890, 0x1650A44, 2, 309, 1257, '波普海豚'),
    SurfSlot(118, 0xE17E48, 0x550D30, 0x550D1C, 0x19C191C, 0x1650D34, 4, 966, 1270, '轻身鳕'),
    SurfSlot(122, 0xE18028, 0x551478, 0x551464, 0x19C1AFC, 0x165147C, 2, 987, 1271, '吃吼霸'),
)
EXTRA_SLOTS = (
    SurfSlot(103, 0xE17D80, 0x5508EC, 0x5508D8, 0x19C1854, 0x16508F0, 3, 603, 1255, '三海地鼠'),
    SurfSlot(122, 0xE18028, 0x551478, 0x551464, 0x19C1AFC, 0x165147C, 3, 645, 1272, '米立龙'),
    SurfSlot(0, 0xE18438, 0x5524E0, 0x5524CC, 0x19C1F0C, 0x16524E4, 2, 309, 1258, '海豚侠', (15, '暮水镇')),
)
ALL_SLOTS = SLOTS + EXTRA_SLOTS


def _word(offset):
    return struct.pack('<I', GBA_BASE + offset)


def _refs(data, offset):
    return list(word_sites(data, GBA_BASE + offset))


@lru_cache(maxsize=1)
def _check_source(source):
    for slot in ALL_SLOTS:
        header = source[slot.header_ref-8:slot.header_ref+12]
        copy = slot.mirror_header_ref
        info = source[slot.info:slot.info+8]
        clone = slot.mirror_table_ref - 4
        rows = tuple(struct.iter_unpack('<BBH', source[slot.table:slot.table+20]))
        if (header[:2] != bytes(slot.area)
                or header != source[copy-8:copy+12]
                or _refs(source, slot.info) != [slot.header_ref, copy]
                or info != source[clone:clone+8] or info[4:] != _word(slot.table)
                or _refs(source, clone) or _refs(source, slot.table) != [slot.info+4, slot.mirror_table_ref]
                or rows[slot.slot][2] != slot.stock or sum(row[2] == slot.stock for row in rows) < 2):
            raise RomError(f'{slot.location} Surf table or its original references differ')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('The coastal encounters require the verified original ROM')
    _check_source(rom.source)
    for slot in ALL_SLOTS:
        if not rom._writable(slot.field, slot.field + 2):
            rom.authorize(slot.field, slot.field + 2, f'{slot.location} Surf species')


def _rows(rom, installed):
    tables = {}
    for slot in ALL_SLOTS:
        if slot.table in tables:
            continue
        for at, size in ((slot.header_ref-8, 20), (slot.mirror_header_ref-8, 20),
                         (slot.info, 8), (slot.mirror_table_ref-4, 8)):
            if rom.read(at, size) != rom.source[at:at+size]:
                raise RomError(f'{slot.location} Surf owner differs')
        tables[slot.table] = bytearray(rom.source[slot.table:slot.table+20])
    for slot in installed:
        struct.pack_into('<H', tables[slot.table], slot.field - slot.table, slot.species)
    for table, expected in tables.items():
        if rom.read(table, len(expected)) != expected:
            raise RomError(f'Coastal Surf rows differ at {table:#x}')


def validate(rom):
    try:
        if any(rom.read(slot.field, 2) != rom.source[slot.field:slot.field+2] for slot in ALL_SLOTS):
            expanded = any(rom.read(slot.field, 2) != rom.source[slot.field:slot.field+2] for slot in EXTRA_SLOTS)
            _rows(rom, ALL_SLOTS if expanded else SLOTS)
        return []
    except (RomError, ValueError) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project, *, expand=False):
    rom, adapter = project.rom, project.adapter
    authorize(rom)
    existing, additions = (SLOTS, EXTRA_SLOTS) if expand else ((), SLOTS)
    _rows(rom, existing)
    if project.wild_encounters._native_maximum() < max(slot.species for slot in additions):
        raise RomError('Coastal species exceed the native encounter limit')
    for slot in additions:
        if adapter.get_record('species', slot.species)['name'].strip() != slot.name:
            raise RomError(f'{slot.location} coastal species identity differs')
    with rom.transaction('Add native Surf habitats for three Paldean species'):
        for slot in additions:
            rom.write(slot.field, struct.pack('<H', slot.species))
        _rows(rom, existing + additions)
    return {slot.town[1] if slot.town else slot.route: slot.species for slot in additions}
