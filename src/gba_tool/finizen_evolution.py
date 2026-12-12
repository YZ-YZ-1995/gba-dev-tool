"""Adapt Finizen's multiplayer-only evolution for this single-player ROM."""

from . import gen9, gen9_evolutions
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

FINIZEN = 1257
PALAFIN = 1258
ROW = {'method': 4, 'qualifier': 0, 'parameter': 38, 'target': PALAFIN, 'auxiliary': 0}


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or adapter.id != 'ultimate-emerald-55':
        raise RomError('Finizen evolution requires the verified source ROM')
    identities, sources, _, evidence, _ = gen9_evolutions._references()
    source = next(row for row in sources if row['source_symbol'] == 'SPECIES_FINIZEN')
    branch = source['branches'][0]
    if (len(source['branches']) != 1 or branch['method'] != 'EVO_LEVEL'
            or branch['parameter'] != '38' or branch['target_symbol'] != 'SPECIES_PALAFIN_ZERO'
            or branch['conditions']):
        raise RomError('Pinned Finizen evolution source differs')
    gen9_evolutions._guard(project, evidence)
    for symbol, ident in (('SPECIES_FINIZEN', FINIZEN), ('SPECIES_PALAFIN_ZERO', PALAFIN)):
        gen9_evolutions._actual_species(project, symbol, {symbol: ident}, identities)
        expected = next(row['fields'] for row in gen9.load_pack()['species'] if row['source_symbol'] == symbol)
        actual = adapter.get_record('species', ident)
        if any(actual[key] != value for key, value in expected.items()):
            raise RomError('Finizen evolution species fields differ: ' + symbol)
    if any(any(row.values()) for row in adapter.get_record('evolutions', FINIZEN)['evolutions']):
        raise RomError('Finizen already has an evolution; refusing to overwrite it')
    # shortcut: multiplayer condition is omitted in this single-player port; upgrade when multiplayer exists.
    with rom.transaction('Adapt Finizen evolution for single-player'):
        adapter.update_record('evolutions', FINIZEN, {'evolutions': [ROW]})
        rows = adapter.get_record('evolutions', FINIZEN)['evolutions']
        if rows[0] != ROW or any(any(row.values()) for row in rows[1:]):
            raise RomError('Finizen evolution readback differs')
    return {'species': FINIZEN, 'target': PALAFIN, 'level': 38,
            'adaptation': 'multiplayer requirement omitted'}
