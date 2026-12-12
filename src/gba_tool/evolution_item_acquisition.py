"""Place the already-installed evolution items in existing wild-item slots."""

import struct

from . import evolution_items
from .rom import RomError

CARRIERS = {489: ('铜镜怪', 812), 490: ('青铜钟', 814), 1157: ('怖思壶', 842)}
ENCOUNTER = 0x9C18E8
SLOT = 1


def install(project):
    encounters = project.wild_encounters
    row = encounters._tables.get(ENCOUNTER)
    if not row or not row['candidate_eligible'] or (34, 55) not in row['maps']:
        raise RomError('Reviewed encounter table is unavailable')
    current = encounters._species(row)
    if current[SLOT] != 42 or current.count(42) < 2 or 1157 in current:
        raise RomError('Reviewed duplicate encounter slot has changed')
    for species, (name, item) in CARRIERS.items():
        record = project.adapter.get_record('species', species)
        if (record['name'].strip() != name or record['items'] != [0, 0]
                or not evolution_items.is_evolution_item(project.rom, project.adapter, item)):
            raise RomError('Wild carrier or evolution item differs')
        if species != 1157 and not any(species in encounters._species(table)
                                       for table in encounters._tables.values()):
            raise RomError('Wild carrier is absent from land encounter tables')
    with project.rom.transaction('Make existing evolution items obtainable from wild carriers'):
        for species, (_, item) in CARRIERS.items():
            project.adapter.update_record('species', species, {'items': [0, item]})
        project.rom.write(ENCOUNTER + SLOT * 4 + 2, struct.pack('<H', 1157))
        issues = [issue for issue in encounters.validate() if issue['severity'] == 'error']
        if issues:
            raise RomError('Wild acquisition validation failed: ' + issues[0]['message'])
    return {species: item for species, (_, item) in CARRIERS.items()}
