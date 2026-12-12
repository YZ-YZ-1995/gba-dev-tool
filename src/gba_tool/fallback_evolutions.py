"""Use native level evolutions for unsupported Gen 9 forms."""

from . import gen9, gen9_evolutions
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = (
    (1209, 'SPECIES_LECHONK', 1210, 'SPECIES_OINKOLOGNE_M', 4, 18),
    (1218, 'SPECIES_TANDEMAUS', 1219, 'SPECIES_MAUSHOLD_THREE', 4, 25),
)


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or adapter.id != 'ultimate-emerald-55':
        raise RomError('Evolution adaptations require the verified source ROM')
    identities, sources, _, evidence, _ = gen9_evolutions._references()
    gen9_evolutions._guard(project, evidence)
    pack = {row['source_symbol']: row for row in gen9.load_pack()['species']}
    for ident, symbol, target, target_symbol, method, level in ROWS:
        source = next(row for row in sources if row['source_symbol'] == symbol)
        branches = source['branches']
        if not any(b['target_symbol'] == target_symbol and b['parameter'] == str(level)
                   for b in branches):
            raise RomError('Pinned evolution source differs: ' + symbol)
        for current_symbol, current_id in ((symbol, ident), (target_symbol, target)):
            gen9_evolutions._actual_species(project, current_symbol, {current_symbol: current_id}, identities)
            actual = adapter.get_record('species', current_id)
            if any(actual[key] != value for key, value in pack[current_symbol]['fields'].items()):
                raise RomError('Evolution species data differs: ' + current_symbol)
        if any(any(row.values()) for row in adapter.get_record('evolutions', ident)['evolutions']):
            raise RomError('Evolution slot already occupied: ' + symbol)
    # shortcut: use the available forms until both species' alternate forms are supported.
    with rom.transaction('Adapt missing Gen 9 evolutions'):
        for ident, _, target, _, method, level in ROWS:
            row = {'method': method, 'qualifier': 0, 'parameter': level, 'target': target, 'auxiliary': 0}
            adapter.update_record('evolutions', ident, {'evolutions': [row]})
            actual = adapter.get_record('evolutions', ident)['evolutions']
            if actual[0] != row or any(any(other.values()) for other in actual[1:]):
                raise RomError('Evolution readback differs')
    return {'species': [row[0] for row in ROWS], 'adaptation': 'available forms'}
