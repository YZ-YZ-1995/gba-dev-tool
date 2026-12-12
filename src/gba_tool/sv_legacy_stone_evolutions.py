"""Add Scarlet/Violet stone alternatives to the ROM's original location evolutions."""

import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import struct
from typing import NamedTuple

from .dex_alias_guard import _mapping
from .gen9_evolutions import _actual_item
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROOT = Path(__file__).resolve().parents[2]
FIELD_NAMES = ('method', 'qualifier', 'parameter', 'target', 'auxiliary')
THUNDER, ICE = 96, 101
STONES = {THUNDER: ('ITEM_THUNDER_STONE', '雷之石', 83), ICE: ('ITEM_ICE_STONE', '冰之石', 885)}
EVIDENCE = (
    'artifacts/ue56-evolution-native-audit.json',
    '2b4505601b191892285c6062e4cf9e3dff2816a79b229fe4adef3471bb078703',
)
API = (
    'references/ue56-pokeapi/pokemon_evolution.csv',
    'e78be51c8805551fffccd5551a556e752e4a76ff1b52482b53b409dd3882e1dd',
)
HEADERS = {
    1: '17a6eaa188036905ecb88b2aeb69d27a46dd035bb33ed4de8b81a02bcc411f1e',
    3: 'd170eba0c1aa2ed8d4c613868b4734b05fb85bd0288c7539c98968f7637bcd7e',
    7: '7787ed38063fef3b363b3a24a937e32132db2ad21c529fbcf469b9e5708ff96f',
}


class Rule(NamedTuple):
    species: int
    dex: int
    target: int
    target_dex: int
    item: int
    old_section: int
    header: int
    target_symbol: str
    api_id: int


RULES = (
    Rule(82, 82, 515, 462, THUNDER, 62, 1, 'MAGNEZONE', 406),
    Rule(320, 299, 529, 476, THUNDER, 62, 3, 'PROBOPASS', 514),
    Rule(790, 737, 791, 738, THUNDER, 62, 7, 'VIKAVOLT', 410),
    Rule(792, 739, 793, 740, ICE, 67, 7, 'CRABOMINABLE', 512),
)


def _locked(filename, digest):
    data = (ROOT / filename).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise RomError(f'Legacy evolution reference differs: {filename}')
    return data


def _verify_sources(project):
    evidence = json.loads(_locked(*EVIDENCE))
    if evidence['source_sha256'] != VERIFIED_SHA256:
        raise RomError('Legacy stone native evidence differs')
    rows = {int(row['id']): row for row in csv.DictReader(StringIO(_locked(*API).decode('utf-8-sig')))}
    headers = {
        gen: _locked(f'references/ue56-upstream/src/data/pokemon/species_info/gen_{gen}_families.h', digest)
        for gen, digest in HEADERS.items()
    }
    for item, (symbol, name, _) in STONES.items():
        _actual_item(project, symbol, {symbol: item}, {symbol: {'name_zh': name}}, evidence)
    for rule in RULES:
        item_symbol, _, api_item = STONES[rule.item]
        source = rows[rule.api_id]
        actual = tuple(int(source[field]) for field in ('evolved_species_id', 'evolution_trigger_id', 'trigger_item_id'))
        branch = f'{{EVO_ITEM, {item_symbol}, SPECIES_{rule.target_symbol}}}'.encode()
        if actual != (rule.target_dex, 3, api_item) or branch not in headers[rule.header]:
            raise RomError(f'Legacy SV stone evolution source differs for {rule.species}')


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Legacy stone evolutions require the verified source ROM')
    _verify_sources(project)
    mapping = _mapping(rom)
    changes = []
    for rule in RULES:
        identities = [
            struct.unpack('<H', rom.read(mapping + 2 * (ident - 1), 2))[0]
            for ident in (rule.species, rule.target)
        ]
        original = dict(zip(FIELD_NAMES, (17, 0, rule.old_section, rule.target, 0)))
        existing = adapter.get_record('evolutions', rule.species)['evolutions']
        if (identities != [rule.dex, rule.target_dex] or existing[0] != original
                or any(any(row.values()) for row in existing[1:])):
            raise RomError(f'Legacy stone evolution or species identity differs for {rule.species}')
        new = dict(zip(FIELD_NAMES, (7, 0, rule.item, rule.target, 0)))
        changes.append((rule, original, new))
    with rom.transaction('Use Scarlet/Violet stones alongside original local evolutions'):
        for rule, original, new in changes:
            rows = [original, new]
            adapter.update_record('evolutions', rule.species, {'evolutions': rows})
            actual = adapter.get_record('evolutions', rule.species)['evolutions']
            if actual[:2] != rows or any(any(row.values()) for row in actual[2:]):
                raise RomError(f'Legacy stone evolution readback differs for {rule.species}')
    return {'added': [{'species': rule.species, 'item': rule.item, 'target': rule.target,
                       'preserved_map_section': rule.old_section} for rule in RULES],
            'used_original_stones': sorted(STONES), 'new_items': 0, 'new_code_bytes': 0}
