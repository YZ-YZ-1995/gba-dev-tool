"""Add compatible species to the original Hoenn fishing tables."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import struct

from .native_coastal_encounters import _refs, _word
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from .word_scan import word_sites


HEADER_MIRROR = 0xBA9AD4
INFO_MIRROR = 0x1100000
ROD_GROUPS = (range(2), range(2, 5), range(5, 10))
ROD_NAMES = ('破旧钓竿', '好钓竿', '厉害钓竿')
NATIVE_SITES = ((0xB4BD8, 0xB4C74), (0xB5024, 0xB505A))
NATIVE_SHA = 'dcb8f3bdb58aa6a6b9d467ffb7a2476a612210d480466682cbd92e4cd2c18c55'


@dataclass(frozen=True)
class FishingSlot:
    map_number: int
    location: str
    header_ref: int
    table: int
    slot: int
    stock: int
    species: int
    name: str

    @property
    def area(self):
        return (0, self.map_number)

    @property
    def info(self):
        return self.table + 40

    @property
    def field(self):
        return self.table + 4 * self.slot + 2

    @property
    def rod(self):
        return next(index for index, slots in enumerate(ROD_GROUPS) if self.slot in slots)


SLOTS = (
    FishingSlot(19, '104 号道路', 0xE17D9C, 0x550978, 1, 129, 1254, '海地鼠'),
    FishingSlot(25, '110 号道路', 0xE17DC4, 0x550A48, 4, 72, 1257, '波普海豚'),
    FishingSlot(36, '121 号道路', 0xE1801C, 0x551434, 6, 313, 1270, '轻身鳕'),
    FishingSlot(37, '122 号水路', 0xE18030, 0x551480, 6, 645, 1271, '吃吼霸'),
    FishingSlot(38, '123 号道路', 0xE18044, 0x551504, 7, 745, 989, '野蛮鲈鱼'),
    FishingSlot(5, '水静市', 0xE183F0, 0x5523B8, 6, 313, 1255, '三海地鼠'),
    FishingSlot(6, '绿岭市', 0xE1842C, 0x55249C, 6, 313, 1258, '海豚侠'),
    FishingSlot(15, '暮水镇', 0xE18440, 0x5524E8, 6, 313, 1272, '米立龙'),
)


def _owners(site):
    return ((site.header_ref - 16, 20), (site.header_ref - 16 + HEADER_MIRROR, 20),
            (site.info, 8), (site.info + INFO_MIRROR, 8))


@lru_cache(maxsize=1)
def _check_source(source):
    if sha256(b''.join(source[a:b] for a, b in NATIVE_SITES)).hexdigest() != NATIVE_SHA:
        raise RomError('Original fishing slot selection differs')
    for site in SLOTS:
        header, mirror, info, copy = (source[a:a + size] for a, size in _owners(site))
        rows = tuple(struct.iter_unpack('<BBH', source[site.table:site.info]))
        same_rod = [rows[index][2] for index in ROD_GROUPS[site.rod]]
        expected_refs = ((site.info, [site.header_ref, site.header_ref + HEADER_MIRROR]),
                         (site.table, [site.info + 4, site.info + 4 + INFO_MIRROR]),
                         (site.info + INFO_MIRROR, []))
        if (header[:2] != bytes(site.area) or header != mirror or header[16:] != _word(site.info)
                or info != copy or info[4:] != _word(site.table)
                or rows[site.slot][2] != site.stock or same_rod.count(site.stock) < 2
                or any(_refs(source, at) != refs or any(
                    next(word_sites(source, bank + at), None) is not None
                    for bank in (0x0A000000, 0x0C000000)) for at, refs in expected_refs)):
            raise RomError(f'{site.location} fishing table references or stock slots differ')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Fishing encounters need the verified original ROM')
    _check_source(rom.source)
    for site in SLOTS:
        if not rom._writable(site.field, site.field + 2):
            rom.authorize(site.field, site.field + 2, f'{site.location} fishing species')


def _check_rows(rom, installed):
    if any(rom.read(a, b - a) != rom.source[a:b] for a, b in NATIVE_SITES):
        raise RomError('Native fishing slot selection changed')
    for site in SLOTS:
        if any(rom.read(a, size) != rom.source[a:a + size] for a, size in _owners(site)):
            raise RomError(f'{site.location} original fishing pointers changed')
        rows = bytearray(rom.source[site.table:site.info])
        if installed:
            struct.pack_into('<H', rows, site.field - site.table, site.species)
        if rom.read(site.table, len(rows)) != rows:
            raise RomError(f'{site.location} fishing row differs')


def validate(rom):
    try:
        if any(rom.read(site.field, 2) != rom.source[site.field:site.field + 2] for site in SLOTS):
            _check_rows(rom, installed=True)
        return []
    except RomError as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _check_rows(rom, installed=False)
    maximum = project.wild_encounters._native_maximum()
    result = []
    for site in SLOTS:
        if (site.species > maximum
                or project.adapter.get_record('species', site.species)['name'].strip() != site.name):
            raise RomError(f'{site.location} fishing species identity differs')
        result.append({'location': site.location, 'map': site.area, 'species': site.species,
                       'name': site.name, 'rod': ROD_NAMES[site.rod], 'slot': site.slot,
                       'levels': tuple(rom.read(site.field - 2, 2)), 'offset': site.field})
    with rom.transaction('Add eight Paldean and White-Striped fishing encounters'):
        for site in SLOTS:
            rom.write(site.field, struct.pack('<H', site.species))
        _check_rows(rom, installed=True)
    return result
