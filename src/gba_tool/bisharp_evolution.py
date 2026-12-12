"""Connect Bisharp to Kingambit using the existing level evolution rule."""
import hashlib
import struct
from pathlib import Path

from . import gen9, gen9_evolutions
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or adapter.id != 'ultimate-emerald-55':
        raise RomError('Bisharp evolution requires the verified source ROM')
    pack = gen9.load_pack()
    path = 'src/data/pokemon/species_info/gen_5_families.h'
    header = (Path(__file__).resolve().parents[2] / 'references/ue56-upstream' / path).read_bytes()
    if (hashlib.sha256(header).hexdigest() != pack['provenance']['supplemental_reference_files'][path]
            or b'{EVO_LEVEL, 0, SPECIES_KINGAMBIT, CONDITIONS({IF_DEFEAT_X_WITH_ITEMS, SPECIES_BISHARP, ITEM_LEADERS_CREST, 3})}' not in header):
        raise RomError('Pinned Bisharp evolution differs')
    identities, _, _, evidence, _ = gen9_evolutions._references()
    gen9_evolutions._guard(project, evidence)
    gen9_evolutions._actual_species(project, 'SPECIES_KINGAMBIT', {'SPECIES_KINGAMBIT': 1277}, identities)
    expected = next(row['fields'] for row in pack['species'] if row['source_symbol'] == 'SPECIES_KINGAMBIT')
    target = adapter.get_record('species', 1277)
    if (struct.unpack_from('<H', rom.source, 0xF50370 + 2 * (678 - 1))[0] != 625
            or adapter.get_record('species', 678)['name'].strip() != '劈斩司令'
            or any(target[key] != value for key, value in expected.items())):
        raise RomError('Bisharp or Kingambit identity differs')
    current = adapter.get_record('evolutions', 678)['evolutions']
    baseline = adapter._baseline_record('evolutions', 678)['evolutions']
    if current != baseline or any(any(row.values()) for row in current):
        raise RomError('Bisharp evolution slot already occupied or changed')
    row = {'method': 4, 'qualifier': 0, 'parameter': 55, 'target': 1277, 'auxiliary': 0}
    # shortcut: level 55 replaces three crest-bearing Bisharp defeats until battle counting exists.
    with rom.transaction('Adapt Bisharp evolution'):
        adapter.update_record('evolutions', 678, {'evolutions': [row]})
        actual = adapter.get_record('evolutions', 678)['evolutions']
        if actual[0] != row or any(any(other.values()) for other in actual[1:]):
            raise RomError('Bisharp evolution readback differs')
    return {'species': 678, 'target': 1277, 'level': 55,
            'adaptation': 'level 55 replaces defeating three crest-bearing Bisharp'}
