"""Place the DLC legends and two rare Paradoxes into verified native routes."""

from dataclasses import dataclass
import struct

from . import native_dex_encounters as encounters
from .adapters import encode_text
from .rom import RomError


SITES = (
    encounters.Site(1311, 1017, 'Ogerpon', 70, (34, 41), 0xA3B3D8, 0xA4C1CC,
                    (15, 10), (15, 11, 4), 0x9F4256, 71,
                    '林间出现了戴面具的宝可梦。{换行}要靠近看看吗？'),
    encounters.Site(1318, 1024, '太乐巴戈斯', 85, (24, 38), 0x4842E8, 0x6DE6F8,
                    (10, 13), (10, 12, 5), 0xA29C0E, 475,
                    '洞壁里的晶石发出了微光。{换行}要查看吗？'),
)


@dataclass(frozen=True)
class Placement:
    species: int
    name: str
    island_map: tuple[int, int]
    island: int
    island_stock: int
    map_id: tuple[int, int]
    destination: int
    destination_stock: int
    levels: tuple[int, int]


# Each destination's slot six replaces a duplicate stock species. The area's
# original level bytes and encounter weights continue through the wild reader.
PLACEMENTS = (
    Placement(1299, '轰鸣月', (34, 19), 0x6D1872, 1103, (34, 57), 0x9C1972, 232, (55, 60)),
    Placement(1300, '铁武者', (34, 20), 0x6DFC32, 292, (35, 49), 0xB006BA, 113, (65, 75)),
)


def _slot(project, field, index, map_id, levels, stock, current):
    rom = project.rom
    base = field - index * 4 - 2
    row = project.wild_encounters._tables.get(base)
    if (row is None or not row['candidate_eligible'] or row['maps'] != [map_id]
            or row['slots'][index] != (*levels, stock)
            or rom.read(field - 2, 4) != struct.pack('<BBH', *levels, current)):
        raise RomError(f'DLC encounter wild row differs in map {map_id}')
    return row


def _wild(project, installed):
    rom = project.rom
    names = rom.pointer(0x144)
    for p in PLACEMENTS:
        island = p.island_stock if installed else p.species
        land = p.species if installed else p.destination_stock
        if rom.read(names + p.species * 11, 11) != encode_text(p.name, 11):
            raise RomError(f'DLC encounter species identity differs for {p.species}')
        _slot(project, p.island, 9, p.island_map, (2, 2), p.island_stock, island)
        row = _slot(project, p.destination, 6, p.map_id, p.levels, p.destination_stock, land)
        if not any(index != 6 and species == p.destination_stock
                   for index, species in enumerate(project.wild_encounters._species(row))):
            raise RomError(f'DLC encounter placement would consume an original species in map {p.map_id}')


def authorize(rom):
    encounters.authorize(rom, SITES)


def validate(project):
    try:
        rom = project.rom
        if any(rom.pointer(site.field) != site.events for site in SITES):
            encounters._owner(project, SITES)
            _wild(project, True)
        return []
    except (RomError, IndexError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'DLC end encounters: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    encounters._dependencies(project, False, SITES)
    _wild(project, False)
    with rom.transaction('Place the two DLC legends and two repeatable late Paradox encounters'):
        stationary = encounters._apply_sites(project, SITES)
        for p in PLACEMENTS:
            rom.write(p.island, struct.pack('<H', p.island_stock))
            rom.write(p.destination, struct.pack('<H', p.species))
        encounters._owner(project, SITES)
        _wild(project, True)
        errors = [issue for issue in project.wild_encounters.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError(errors[0]['message'])
    return {'stationary': stationary, 'repeatable': [
        {'species': p.species, 'map': p.map_id, 'levels': p.levels,
         'former_slot': p.island, 'wild_slot': p.destination} for p in PLACEMENTS
    ]}
