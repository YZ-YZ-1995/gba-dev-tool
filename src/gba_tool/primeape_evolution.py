"""Adapt Primeape's usage-count evolution to the existing known-move rule."""
import json

from . import gen9, gen9_evolutions, gen9_learnsets
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or adapter.id != 'ultimate-emerald-55':
        raise RomError('Primeape evolution requires the verified source ROM')
    source = json.loads(gen9_learnsets._checked(gen9_learnsets.LEARNSETS_PATH,
                                                gen9_learnsets.LEARNSETS_SHA256))
    path = 'src/data/pokemon/species_info/gen_1_families.h'
    header = gen9_learnsets._checked(gen9_learnsets.ROOT / 'references/ue56-upstream' / path,
                                     source['source_sha256'][path]).decode('utf8')
    block = header[header.index('[SPECIES_PRIMEAPE]'):header.index('[SPECIES_ANNIHILAPE]')]
    if ('{EVO_LEVEL, 0, SPECIES_ANNIHILAPE, '
            'CONDITIONS({IF_USED_MOVE_X_TIMES, MOVE_RAGE_FIST, 20})}') not in block:
        raise RomError('Pinned Primeape evolution differs')
    identities, _, _, evidence, _ = gen9_evolutions._references()
    gen9_evolutions._guard(project, evidence)
    gen9_evolutions._actual_species(project, 'SPECIES_ANNIHILAPE',
                                    {'SPECIES_ANNIHILAPE': 1273}, identities)
    expected = next(row for row in gen9.load_pack()['species']
                    if row['source_symbol'] == 'SPECIES_ANNIHILAPE')
    target = adapter.get_record('species', 1273)
    if (adapter.get_record('species', 57)['name'].strip() != '火暴猴'
            or adapter.get_record('moves', 976)['name'].strip() != '愤怒之拳'
            or any(target[key] != value for key, value in expected['fields'].items())
            or not any(row['move'] == 976 for row in adapter.get_record('level_up', 57)['moves'])):
        raise RomError('Primeape, Rage Fist or target identity differs')
    current = adapter.get_record('evolutions', 57)['evolutions']
    baseline = adapter._baseline_record('evolutions', 57)['evolutions']
    if current != baseline or any(any(row.values()) for row in current):
        raise RomError('Primeape evolution slot already occupied or changed')
    row = {'method': 16, 'qualifier': 0, 'parameter': 976, 'target': 1273, 'auxiliary': 0}
    # shortcut: knowing the move replaces 20 uses until usage counters are implemented.
    with rom.transaction('Adapt Primeape evolution'):
        adapter.update_record('evolutions', 57, {'evolutions': [row]})
        actual = adapter.get_record('evolutions', 57)['evolutions']
        if actual[0] != row or any(any(other.values()) for other in actual[1:]):
            raise RomError('Primeape evolution readback differs')
    return {'species': 57, 'target': 1273, 'move': 976,
            'adaptation': 'knowing Rage Fist replaces using it 20 times'}
