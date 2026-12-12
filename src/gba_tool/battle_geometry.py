"""Apply pinned geometry only to complete, byte-exact imported battle artwork."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from .adapters import decode_text
from .ogerpon_display import LEGACY_NAME, NAME, SPECIES
from .resources import _decode_lz77
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

DATA = Path(__file__).with_name('data') / 'battle_geometry.json'
DATA_SHA256 = '3a2b3fffce15ec4d73ec4816d158c5cde25cceded8d5543629bb25c2f8023719'
ASSETS = {'front_sprite': 'front', 'back_sprite': 'back',
          'normal_palette': 'normal', 'shiny_palette': 'shiny'}


def _matching_name(species, name, expected):
    name = name.strip()
    return name == expected or (species == SPECIES and name in (LEGACY_NAME, NAME))


@lru_cache(maxsize=1)
def _rows():
    try:
        data = DATA.read_bytes()
        if hashlib.sha256(data).hexdigest() != DATA_SHA256:
            raise RomError('Pinned battle geometry catalog fingerprint differs')
        return {int(i): row for i, row in json.loads(data)['species'].items()}
    except (OSError, ValueError) as error:
        raise RomError('Cannot load pinned battle geometry: ' + str(error)) from error


def matches(rom, layout, kind, species, value):
    row = _rows().get(species)
    if (rom.sha256 != VERIFIED_SHA256 or row is None
            or kind not in row['values'] or value != bytes.fromhex(row['values'][kind])):
        return False
    try:
        name = decode_text(rom.read(layout['species_names'] + species * 11, 11))
        if not _matching_name(species, name, row['name']):
            return False
        for asset, table in ASSETS.items():
            at = rom.pointer(layout[table] + species * 8)
            decoded, _ = _decode_lz77(rom.read(at, min(0x4000, len(rom.data) - at)), 0x10000)
            if hashlib.sha256(decoded).hexdigest() != row['assets'][asset]:
                return False
        return True
    except (RomError, ValueError):
        return False


def _prepare(project):
    from .species_addition import TABLES
    addition, rom = project.species_addition, project.rom
    if rom.sha256 != VERIFIED_SHA256 or addition is None or not addition.active:
        raise RomError('Battle geometry requires the expanded verified source project')
    layout, prepared = addition.layout, []
    for species in range(1200, 1200 + addition.new_id_count):
        row = _rows().get(species)
        if row is None or not _matching_name(species, project.adapter.get_record('species', species)['name'], row['name']):
            continue
        if any(hashlib.sha256(project.resources._asset(species, kind)['decoded']).hexdigest() != digest
               for kind, digest in row['assets'].items()):
            continue
        writes, values = [], {}
        for kind, encoded in row['values'].items():
            expected = bytes.fromhex(encoded)
            base, stride = TABLES[kind]
            at = layout[kind] + species * stride
            before = rom.read(at, stride)
            template = rom.source[base + stride:base + stride * 2]
            if before not in (template, expected):
                raise RomError(f'Battle geometry unexpected {kind} row for species {species}')
            values[kind] = {'before': before.hex(), 'after': expected.hex()}
            if before != expected:
                writes.append((at, expected))
        prepared.append({'species': species, 'name': row['name'], 'source_symbol': row['source_symbol'],
                         'values': values, 'writes': writes, 'front_animation': row['front_animation']})
    return prepared


def plan(project):
    rows = _prepare(project)
    return {'matched_species': len(rows), 'changed_species': sum(bool(row['writes']) for row in rows),
            'changed_rows': sum(len(row['writes']) for row in rows), 'allocation_bytes': 0,
            'species': [{key: value for key, value in row.items() if key != 'writes'} for row in rows],
            'animation_ids_not_transferred': [row['species'] for row in rows if row['front_animation']]}


def install(project):
    addition, rom = project.species_addition, project.rom
    if addition is None or addition.validate():
        raise RomError('Battle geometry requires valid current species tables')
    prepared = _prepare(project)
    if not prepared:
        raise RomError('No complete pinned battle artwork is currently installed')
    with rom.transaction('Synchronize pinned battle sprite dimensions, positions and elevation'):
        for row in prepared:
            for at, data in row['writes']:
                rom.write(at, data)
        if addition.validate():
            raise RomError('Battle geometry did not pass native species validation')
    return {'matched_species': len(prepared),
            'changed_species': sum(bool(row['writes']) for row in prepared),
            'changed_rows': sum(len(row['writes']) for row in prepared), 'allocation_bytes': 0,
            'species': [row['species'] for row in prepared]}
