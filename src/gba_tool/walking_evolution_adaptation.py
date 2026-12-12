"""Use existing friendship evolution for the three unsupported walking evolutions."""

from . import gen9, gen9_evolutions
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = ((1216, 'SPECIES_PAWMO', 1217, 'SPECIES_PAWMOT'),
        (1240, 'SPECIES_BRAMBLIN', 1241, 'SPECIES_BRAMBLEGHAST'),
        (1247, 'SPECIES_RELLOR', 1248, 'SPECIES_RABSCA'))


def install(project):
    if project.rom.sha256 != VERIFIED_SHA256 or project.adapter.id != 'ultimate-emerald-55':
        raise RomError('Walking evolution adaptation requires the verified source ROM')
    identities, sources, _, evidence, _ = gen9_evolutions._references()
    gen9_evolutions._guard(project, evidence)
    pack = {row['source_symbol']: row for row in gen9.load_pack()['species']}
    for ident, symbol, target, target_symbol in ROWS:
        entry = next(row for row in sources if row['source_symbol'] == symbol)
        if len(entry['branches']) != 1:
            raise RomError('Unexpected walking evolution branches: ' + symbol)
        branch = entry['branches'][0]
        if (branch['method'] != 'EVO_LEVEL' or branch['parameter'] != '0'
                or branch['target_symbol'] != target_symbol
                or branch['conditions'] != [['IF_MIN_OVERWORLD_STEPS', '1000']]):
            raise RomError('Pinned walking evolution differs: ' + symbol)
        for current_symbol, current_id in ((symbol, ident), (target_symbol, target)):
            gen9_evolutions._actual_species(project, current_symbol, {current_symbol: current_id}, identities)
            actual = project.adapter.get_record('species', current_id)
            if any(actual[key] != value for key, value in pack[current_symbol]['fields'].items()):
                raise RomError('Walking evolution species data differs: ' + current_symbol)
        if any(any(row.values()) for row in project.adapter.get_record('evolutions', ident)['evolutions']):
            raise RomError('Walking evolution slot already occupied: ' + symbol)
    # shortcut: friendship 220 replaces 1000 following steps until step tracking is implemented.
    with project.rom.transaction('Adapt walking evolutions to friendship'):
        for ident, _, target, _ in ROWS:
            row = {'method': 1, 'qualifier': 0, 'parameter': 0, 'target': target, 'auxiliary': 0}
            project.adapter.update_record('evolutions', ident, {'evolutions': [row]})
            actual = project.adapter.get_record('evolutions', ident)['evolutions']
            if actual[0] != row or any(any(other.values()) for other in actual[1:]):
                raise RomError('Walking evolution readback differs')
    return {'species': [row[0] for row in ROWS], 'condition': 'friendship 220 and level up',
            'adaptation': 'friendship replaces 1000 following steps'}
