"""Use the SV night window for Greavard's native level evolution only."""

import struct

from . import gen9, gen9_evolutions as evolution
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


DISPATCH = 0x1F081C4 + 19 * 4
ORIGINAL = 0x09F05780


def authorize(rom):
    if struct.unpack_from('<I', rom.source, DISPATCH)[0] != ORIGINAL:
        raise RomError('Native night dispatcher source differs')
    rom.authorize(DISPATCH, DISPATCH + 4, 'Verified native night evolution dispatcher')


def _code(species):
    # The native frame stores the actual species at sp+28. Preserve its usual
    # 18:00 start for all other species and resume at the original time helper.
    instructions = (0x9B07, 0x4A04, 0x4293, 0xD101, 0x2014, 0xE000,
                    0x2012, 0x2105, 0x4B01, 0x4718)
    return struct.pack('<10HII', *instructions, species, 0x09F05785)


def _check_native(rom, evidence):
    from .native_paldean_wooper import EVOLUTION, effective_hook

    for name in ('entry_jump', 'dispatch', 'level_and_qualifier', 'night', 'time_helper', 'common_mode_and_return', 'held_effect', 'held_effect_item_exception'):
        part = evidence['byte_evidence'][name]
        start = int(part['start'], 16)
        expected = bytes.fromhex(part['hex'])
        actual = rom.read(start, len(expected))
        if start == EVOLUTION:
            actual = effective_hook(rom, start, actual)
        if actual != expected:
            raise RomError('Native evolution instructions differ: ' + name)


def _identity(project, symbol, mapping, identities):
    target = evolution._actual_species(project, symbol, mapping, identities)
    expected = next(row['fields'] for row in gen9.load_pack()['species'] if row['source_symbol'] == symbol)
    current = project.adapter.get_record('species', target)
    if any(current[key] != value for key, value in expected.items()):
        raise RomError('Current species fields differ from pinned identity: ' + symbol)
    return target


def validate(project):
    rom = project.rom
    value = struct.unpack('<I', rom.read(DISPATCH, 4))[0]
    if value == ORIGINAL:
        for index in range(1200, project.adapter.species_count):
            if project.adapter.get_record('species', index)['name'].strip() == '墓仔狗':
                rows = project.adapter.get_record('evolutions', index)['evolutions']
                if any(row['method'] == 19 and row['target'] for row in rows):
                    return [{'severity': 'error', 'message': 'Greavard night evolution requires its verified night patch'}]
        return []
    try:
        at = value - 0x08000000
        if (at, at + 28) not in rom.allocations:
            raise RomError('Night dispatcher has no verified code allocation')
        code = rom.read(at, 28)
        species = struct.unpack_from('<I', code, 20)[0]
        if code != _code(species):
            raise RomError('Night dispatcher instructions differ')
        identities, _, _, evidence, _ = evolution._references()
        _check_native(rom, evidence)
        mapping = {'SPECIES_GREAVARD': species}
        evolution._actual_species(project, 'SPECIES_GREAVARD', mapping, identities)
        rows = project.adapter.get_record('evolutions', species)['evolutions']
        row = rows[0]
        if (row['method'], row['qualifier'], row['parameter'], row['auxiliary']) != (19, 0, 30, 0):
            raise RomError('Greavard night evolution row differs')
        evolution._actual_species(project, 'SPECIES_HOUNDSTONE',
                                  {'SPECIES_HOUNDSTONE': row['target']}, identities)
        if row['target'] == species or any(any(item.values()) for item in rows[1:]):
            raise RomError('Greavard evolution target or extra rows differ')
    except (RomError, IndexError, KeyError, struct.error, ValueError) as error:
        return [{'severity': 'error', 'message': 'Invalid Greavard night patch: ' + str(error)}]
    return []


def install(project, mapping):
    """Install one verified evolution in an isolated project transaction."""
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or project.adapter.id != 'ultimate-emerald-55':
        raise RomError('Greavard evolution requires the verified UE55 source')
    species, rows, _, evidence, _ = evolution._references()
    source = next(row for row in rows if row['source_symbol'] == 'SPECIES_GREAVARD')
    if (len(source['branches']) != 1 or source['branches'][0]['method'] != 'EVO_LEVEL'
            or source['branches'][0]['parameter'] != '30'
            or source['branches'][0]['target_symbol'] != 'SPECIES_HOUNDSTONE'
            or source['branches'][0]['conditions'] != [['IF_TIME', 'TIME_NIGHT']]):
        raise RomError('Pinned Greavard evolution expression differs')
    if (not isinstance(mapping, dict) or set(mapping) != {'SPECIES_GREAVARD', 'SPECIES_HOUNDSTONE'}
            or any(type(value) is not int for value in mapping.values()) or len(set(mapping.values())) != 2):
        raise RomError('Exactly two distinct actual species IDs are required')
    greavard = _identity(project, 'SPECIES_GREAVARD', mapping, species)
    houndstone = _identity(project, 'SPECIES_HOUNDSTONE', mapping, species)
    _check_native(rom, evidence)
    if rom.read(DISPATCH, 4) != struct.pack('<I', ORIGINAL):
        raise RomError('Native night dispatch already changed')
    current = project.adapter.get_record('evolutions', greavard)['evolutions']
    if any(any(row.values()) for row in current):
        raise RomError('Greavard already has an evolution; refusing to replace it')
    row = {'method': 19, 'qualifier': 0, 'parameter': 30,
           'target': houndstone, 'auxiliary': 0}
    with rom.transaction('Install exact Greavard night evolution'):
        code = _code(greavard)
        at = rom.allocate(len(code))
        rom.write(at, code)
        rom.write(DISPATCH, struct.pack('<I', 0x08000000 + at))
        project.adapter.update_record('evolutions', greavard, {'evolutions': [row]})
        written = project.adapter.get_record('evolutions', greavard)['evolutions']
        if written[0] != row or any(any(item.values()) for item in written[1:]):
            raise RomError('Greavard evolution row readback differs')
        errors = [issue for issue in project.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError('Greavard evolution validation failed: ' + errors[0]['message'])
    return {'greavard': greavard, 'houndstone': houndstone, 'code_offset': at,
            'hours': '20:00-05:59', 'level': 30}
