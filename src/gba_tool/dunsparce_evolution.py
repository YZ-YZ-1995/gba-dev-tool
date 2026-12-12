"""Connect Dunsparce to the available Dudunsparce form using the native move check."""
import json

from . import gen9, gen9_evolutions, gen9_learnsets
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or adapter.id != 'ultimate-emerald-55':
        raise RomError('Dunsparce evolution requires the verified source ROM')
    source = json.loads(gen9_learnsets._checked(gen9_learnsets.LEARNSETS_PATH,
                                                gen9_learnsets.LEARNSETS_SHA256))
    path = 'src/data/pokemon/species_info/gen_2_families.h'
    header = gen9_learnsets._checked(gen9_learnsets.ROOT / 'references/ue56-upstream' / path,
                                     source['source_sha256'][path]).decode('utf8')
    block = header[header.index('[SPECIES_DUNSPARCE]'):header.index('[SPECIES_DUDUNSPARCE_TWO_SEGMENT]')]
    for branch in ('{EVO_LEVEL, 0, SPECIES_DUDUNSPARCE_TWO_SEGMENT, CONDITIONS({IF_KNOWS_MOVE, MOVE_HYPER_DRILL}, {IF_PID_MODULO_100_GT, 0})}',
                   '{EVO_LEVEL, 0, SPECIES_DUDUNSPARCE_THREE_SEGMENT, CONDITIONS({IF_KNOWS_MOVE, MOVE_HYPER_DRILL}, {IF_PID_MODULO_100_EQ, 0})}'):
        if branch not in block:
            raise RomError('Pinned Dunsparce evolution differs')
    identities, _, _, evidence, _ = gen9_evolutions._references()
    gen9_evolutions._guard(project, evidence)
    gen9_evolutions._actual_species(project, 'SPECIES_DUDUNSPARCE_TWO_SEGMENT',
                                    {'SPECIES_DUDUNSPARCE_TWO_SEGMENT': 1276}, identities)
    expected = next(row for row in gen9.load_pack()['species']
                    if row['source_symbol'] == 'SPECIES_DUDUNSPARCE_TWO_SEGMENT')
    target = adapter.get_record('species', 1276)
    if (adapter.get_record('species', 206)['name'].strip() != '土龙弟弟'
            or adapter.get_record('moves', 974)['name'].strip() != '强力钻'
            or any(target[key] != value for key, value in expected['fields'].items())
            or not any(row['move'] == 974 for row in adapter.get_record('level_up', 206)['moves'])):
        raise RomError('Dunsparce, Hyper Drill or target identity differs')
    current = adapter.get_record('evolutions', 206)['evolutions']
    if any(any(row.values()) for row in current):
        raise RomError('Dunsparce evolution slot already occupied')
    row = {'method': 16, 'qualifier': 0, 'parameter': 974, 'target': 1276, 'auxiliary': 0}
    # shortcut: all become two-segment until the three-segment form is implemented.
    with rom.transaction('Add Dunsparce evolution'):
        adapter.update_record('evolutions', 206, {'evolutions': [row]})
        actual = adapter.get_record('evolutions', 206)['evolutions']
        if actual[0] != row or any(any(other.values()) for other in actual[1:]):
            raise RomError('Dunsparce evolution readback differs')
    return {'species': 206, 'target': 1276, 'move': 974, 'adaptation': 'two-segment only'}
