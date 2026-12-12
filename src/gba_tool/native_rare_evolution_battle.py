"""Project saved species forms into native battle weights and Transform."""

import struct

from . import (native_gen9_battle_weights as weight, native_ivy_cudgel_transform as ivy,
               native_rare_evolution_forms as forms, native_tauros_form as tauros,
               native_zero_to_hero as party)
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


MAUSHOLD_WEIGHT, DUDUNSPARCE_WEIGHT = 28, 474
PARTS = ('variant', 'weight')
MAGIC = b'EVOWGT1\0'
DIRECTORY = struct.Struct('<2I')
ROAMING_MAGIC = b'EVOWGT2\0'
ROAMING_DIRECTORY = struct.Struct('<3I')
GOURGEIST_MAGIC = b'EVOWGT3\0'
GOURGEIST_DIRECTORY = struct.Struct('<4I')
BLOODMOON_MAGIC = b'EVOWGT4\0'
BLOODMOON_DIRECTORY = struct.Struct('<5I')
PUMPKABOO_MAGIC = b'EVOWGT5\0'


def _variant(tag, fallback, roaming=0, sizes=0, moon=0, family=False):
    # Read the real party slot when original, or the same copied bit already
    # used by Tauros and Ogerpon for a successful Transform.
    roaming_species, roaming_read, roaming_call = [], [], []
    size_species, size_read, size_call = [], [], []
    if roaming:
        from .native_gimmighoul_roaming import SPECIES as ghoul

        roaming_species = [('b', 0, 'check'), ('ldr', 1, ghoul), ('h', 0x4288)]
        roaming_read = [('h', 0x882A), ('ldr', 1, ghoul), ('h', 0x428A), ('b', 0, 'roaming')]
        roaming_call = [('label', 'roaming'), *_call(roaming), ('h', 0xBD70)]
    if sizes:
        from .native_gourgeist_sizes import SPECIES as gourgeist

        size_species = [('b', 0, 'check'), ('ldr', 1, gourgeist), ('h', 0x4288)]
        size_read = [('h', 0x882A), ('ldr', 1, gourgeist), ('h', 0x428A), ('b', 0, 'gourgeist')]
        size_call = [('label', 'gourgeist'), *_call(sizes), ('h', 0xBD70)]
        other_size = []
        if family:
            size_species.extend([('b', 0, 'check'), ('h', 0x3901, 0x4288)])
            size_read.extend([('h', 0x3901, 0x428A), ('b', 0, 'gourgeist')])
            other_size = [('b', 0, 'apply_high'), ('h', 0x3B01, 0x4299)]
        copied = [
            ('h', 0x2000), ('ldr', 3, ivy.LOW), ('h', 0x421A), ('b', 0, 'high'), ('h', 0x2001),
            ('label', 'high'), ('h', 0x8829), ('ldr', 3, gourgeist), ('h', 0x4299),
            *other_size, ('b', 1, 'return'), ('label', 'apply_high'),
            ('ldr', 3, ivy.HIGH), ('h', 0x421A), ('b', 0, 'return'), ('h', 0x3002),
            ('label', 'return'), ('h', 0xBD70),
        ]
    else:
        copied = [('ldr', 3, ivy.LOW), ('h', 0x421A), ('b', 0, 'ordinary'), ('h', 0x2001, 0xBD70)]
    moon_species, moon_read, moon_call = [], [], []
    if moon:
        from .native_bloodmoon_ursaluna import SPECIES

        moon_species = [('b', 0, 'check'), ('ldr', 1, SPECIES), ('h', 0x4288)]
        moon_read = [('h', 0x882A), ('ldr', 1, SPECIES), ('h', 0x428A), ('b', 0, 'bloodmoon')]
        moon_call = [('label', 'bloodmoon'), *_call(moon), ('h', 0xBD70)]
    return _assemble([
        ('h', 0xB570, 0x0004, 0x2C03), ('b', 8, 'fallback'),
        ('h', 0x2558, 0x4365), ('ldr', 0, party.MONS), ('h', 0x182D, 0x8828),
        ('ldr', 1, forms.MAUSHOLD), ('h', 0x4288), ('b', 0, 'check'),
        ('ldr', 1, forms.DUDUNSPARCE), ('h', 0x4288), *roaming_species, *size_species, *moon_species,
        ('b', 1, 'fallback'),
        ('label', 'check'), ('h', 0x6D28), ('ldr', 1, ivy.TRANSFORMED), ('h', 0x4208), ('b', 1, 'copied'),
        ('h', 0x0062), ('ldr', 0, party.INDEXES), ('h', 0x5A86, 0x2E05), ('b', 8, 'ordinary'),
        ('h', 0x0020), *_call(party.GET_SIDE), ('h', 0x2800), ('b', 0, 'player'),
        ('ldr', 1, party.ENEMY), ('b', 14, 'select'), ('label', 'player'), ('ldr', 1, party.PLAYER),
        ('label', 'select'), ('h', 0x2064, 0x4370, 0x1840), *roaming_read, *size_read, *moon_read,
        *_call(tag), ('h', 0xBD70), *roaming_call, *size_call, *moon_call,
        ('label', 'copied'), ('ldr', 2, ivy.HEAP), ('h', 0x6812, 0x2A00), ('b', 0, 'ordinary'),
        ('ldr', 3, ivy.CACHE), ('h', 0x58D2, 0x40E2), *copied,
        ('label', 'ordinary'), ('h', 0x2000, 0xBD70),
        ('label', 'fallback'), ('h', 0x0020), *_call(fallback), ('h', 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def _weight(variant, fallback, roaming=False, size_weights=0, moon=False, pump_weights=0):
    # The original mode comparison leaves Z set. Keep non-battle dimensions
    # and the generic table intact, returning before native weight modifiers.
    roaming_species, roaming_weight = [], []
    size_species, size_weight, preserve_index = [], [], []
    if roaming:
        from .native_gimmighoul_roaming import SPECIES as ghoul, WEIGHT as ghoul_weight

        roaming_species = [('b', 0, 'check'), ('ldr', 2, ghoul), ('h', 0x4290)]
        roaming_weight = [('ldr', 2, ghoul), ('h', 0x4290), ('b', 1, 'heavy'),
                          ('h', 0x2000 | ghoul_weight), ('b', 14, 'return'), ('label', 'heavy')]
    if size_weights:
        from .native_gourgeist_sizes import SPECIES as gourgeist

        size_species = [('b', 0, 'check'), ('ldr', 2, gourgeist), ('h', 0x4290)]
        size_weight = [('ldr', 2, gourgeist), ('h', 0x4290), ('b', 1, 'dudunsparce_weight'),
                       ('ldr', 2, size_weights), ('h', 0x0049, 0x5A50), ('b', 14, 'return'),
                       ('label', 'dudunsparce_weight')]
        if pump_weights:
            size_species.extend([('b', 0, 'check'), ('h', 0x3A01, 0x4290)])
            size_weight = [
                ('ldr', 2, gourgeist), ('h', 0x4290), ('b', 0, 'gourgeist_weight'),
                ('h', 0x3A01, 0x4290), ('b', 1, 'dudunsparce_weight'),
                ('ldr', 2, pump_weights), ('b', 14, 'read_size'),
                ('label', 'gourgeist_weight'), ('ldr', 2, size_weights), ('label', 'read_size'),
                ('h', 0x0049, 0x5A50), ('b', 14, 'return'), ('label', 'dudunsparce_weight'),
            ]
        preserve_index = [('h', 0x4601)]
    moon_species, moon_weight = [], []
    if moon:
        from .native_bloodmoon_ursaluna import SPECIES, WEIGHT

        moon_species = [('b', 0, 'check'), ('ldr', 2, SPECIES), ('h', 0x4290)]
        moon_weight = [('ldr', 2, SPECIES), ('h', 0x4290), ('b', 1, 'ordinary_heavy'),
                       ('ldr', 0, WEIGHT), ('b', 14, 'return'), ('label', 'ordinary_heavy')]
    return _assemble([
        ('b', 1, 'native'),
        ('ldr', 2, forms.MAUSHOLD), ('h', 0x4290), ('b', 0, 'check'),
        ('ldr', 2, forms.DUDUNSPARCE), ('h', 0x4290), *roaming_species, *size_species, *moon_species,
        ('b', 1, 'native'),
        ('label', 'check'), ('h', 0x9B01), ('ldr', 2, weight.LOOKUP_RETURN), ('h', 0x4293), ('b', 1, 'native'),
        ('h', 0xB401, 0x0028), *_call(variant), *preserve_index, ('h', 0x2800, 0xBC01), ('b', 0, 'native'),
        ('ldr', 2, forms.MAUSHOLD), ('h', 0x4290), ('b', 1, 'dudunsparce'),
        ('h', 0x2000 | MAUSHOLD_WEIGHT), ('b', 14, 'return'),
        ('label', 'dudunsparce'), *roaming_weight, *size_weight, *moon_weight, ('ldr', 0, DUDUNSPARCE_WEIGHT),
        ('label', 'return'), ('ldr', 3, 0x09D4B125), ('h', 0x4718),
        ('label', 'native'), ('h', 0x2C01), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _programs(at, previous, tag, roaming=0, sizes=None, moon=0):
    pointers = tuple(at[key] for key in PARTS)
    pump_weights = sizes.get('pump_weights', 0) if sizes else 0
    if moon:
        magic = PUMPKABOO_MAGIC if pump_weights else BLOODMOON_MAGIC
        trailer = magic + BLOODMOON_DIRECTORY.pack(*pointers, roaming, sizes['tag'], moon)
    elif sizes:
        trailer = GOURGEIST_MAGIC + GOURGEIST_DIRECTORY.pack(*pointers, roaming, sizes['tag'])
    elif roaming:
        trailer = ROAMING_MAGIC + ROAMING_DIRECTORY.pack(*pointers, roaming)
    else:
        trailer = MAGIC + DIRECTORY.pack(*pointers)
    return {'variant': _variant(tag, previous['copy'], roaming, sizes['tag'] if sizes else 0, moon, bool(pump_weights)),
            'weight': _weight(at['variant'], previous['weight'], bool(roaming), sizes['weights'] if sizes else 0,
                              bool(moon), pump_weights) + trailer}


def _weights_in_sources():
    for file, species, expected in (('gen_9_families.h', 'MAUSHOLD_FOUR', MAUSHOLD_WEIGHT),
                                    ('gen_2_families.h', 'DUDUNSPARCE_THREE_SEGMENT', DUDUNSPARCE_WEIGHT)):
        source = (forms.SOURCES/file).read_text(encoding='utf-8')
        after = source.split(f'[SPECIES_{species}]', 1)[1].split('\n    [SPECIES_', 1)[0]
        if f'.weight = {expected},' not in after:
            raise RomError(f'Pinned alternate evolution weight differs for {species}')


def shared_dispatch(rom, previous, old):
    if rom.read(weight.SITE, 8) == tauros._hook(weight.SITE, previous['weight']):
        return {}
    form = forms.routes(rom)
    if not form:
        raise RomError('Alternate battle weights require saved evolution forms')
    weight_at = rom.pointer(weight.SITE+4)-1
    end = dict(rom.allocations).get(weight_at, weight_at)
    basic = weight_at+len(_weight(0, 0))
    extended = weight_at+len(_weight(0, 0, True))
    mapped = weight_at+len(_weight(0, 0, True, GBA_BASE))
    moon_at = weight_at+len(_weight(0, 0, True, GBA_BASE, True))
    family_at = weight_at+len(_weight(0, 0, True, GBA_BASE, True, GBA_BASE + 8))
    family = end == family_at + len(PUMPKABOO_MAGIC) + BLOODMOON_DIRECTORY.size and rom.read(family_at, 8) == PUMPKABOO_MAGIC
    roaming = 0
    sizes = None
    moon = 0
    if end == basic+len(MAGIC)+DIRECTORY.size and rom.read(basic, len(MAGIC)) == MAGIC:
        pointers = DIRECTORY.unpack(rom.read(basic+len(MAGIC), DIRECTORY.size))
    elif end == extended+len(ROAMING_MAGIC)+ROAMING_DIRECTORY.size and rom.read(extended, len(ROAMING_MAGIC)) == ROAMING_MAGIC:
        from . import native_gimmighoul_roaming as ghoul

        *pointers, roaming = ROAMING_DIRECTORY.unpack(rom.read(extended+len(ROAMING_MAGIC), ROAMING_DIRECTORY.size))
        ghoul.recognize_wild(rom, roaming)
    elif end == mapped+len(GOURGEIST_MAGIC)+GOURGEIST_DIRECTORY.size and rom.read(mapped, 8) == GOURGEIST_MAGIC:
        from . import native_gimmighoul_roaming as ghoul, native_gourgeist_sizes as gourgeist

        *pointers, roaming, sizes_tag = GOURGEIST_DIRECTORY.unpack(
            rom.read(mapped+len(GOURGEIST_MAGIC), GOURGEIST_DIRECTORY.size))
        ghoul.recognize_wild(rom, roaming)
        sizes = gourgeist.recognize_wild(rom, sizes_tag)
    elif family or (end == moon_at+len(BLOODMOON_MAGIC)+BLOODMOON_DIRECTORY.size and rom.read(moon_at, 8) == BLOODMOON_MAGIC):
        from . import native_bloodmoon_ursaluna as bloodmoon, native_gimmighoul_roaming as ghoul
        from . import native_gourgeist_sizes as gourgeist

        directory_at = (family_at if family else moon_at) + len(BLOODMOON_MAGIC)
        *pointers, roaming, sizes_tag, moon = BLOODMOON_DIRECTORY.unpack(rom.read(directory_at, BLOODMOON_DIRECTORY.size))
        ghoul.recognize_wild(rom, roaming)
        sizes = gourgeist.recognize_wild(rom, sizes_tag, family)
        if bloodmoon.routes(rom).get('tag') != (moon | 1):
            raise RomError('Bloodmoon battle weight tag owner differs')
    else:
        raise RomError('Alternate evolution battle form directory differs')
    at = dict(zip(PARTS, pointers))
    for key, payload in _programs(at, previous, form['tag'], roaming, sizes, moon).items():
        start = at[key]-GBA_BASE
        if start % 4 or (start, start+len(payload)) not in rom.allocations or rom.read(start, len(payload)) != payload:
            raise RomError(f'Alternate evolution battle form runtime differs for {key}')
    from .native_mega_z_weights import transform_variant

    copied = transform_variant(rom, at['variant'])
    transform = ivy._transform(copied, old['write'])
    if (rom.read(weight.SITE, 8) != tauros._hook(weight.SITE, at['weight'])
            or rom.read(previous['transform']-GBA_BASE, len(transform)) != transform):
        raise RomError('Alternate evolution battle weight and Transform dispatch differ')
    if roaming:
        at['roaming'] = roaming
    if sizes:
        at['gourgeist'] = sizes['tag']
    if moon:
        at['bloodmoon'] = moon
    if family:
        at['pumpkaboo'] = sizes['tag']
    if copied != at['variant']:
        at['transform_variant'] = copied
    return at


def install(project):
    rom = project.rom
    weight.authorize(rom)
    previous, old = tauros._owner(rom)
    form = forms.routes(rom)
    if not previous or not form or shared_dispatch(rom, previous, old):
        raise RomError('Alternate battle weights require existing Tauros and saved evolution forms')
    _weights_in_sources()
    weight._owner(rom)
    sizes = {key: len(data) for key, data in _programs(dict.fromkeys(PARTS, GBA_BASE), previous, form['tag']).items()}
    with rom.transaction('Use the evolved forms’ weight for battle and Transform'):
        at = {key: GBA_BASE+_allocate_best(rom, sizes[key], 0, len(rom.data))
              for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, data in _programs(at, previous, form['tag']).items():
            rom.write(at[key]-GBA_BASE, data)
        rom.write(previous['transform']-GBA_BASE, ivy._transform(at['variant'], old['write']))
        rom.write(weight.SITE, tauros._hook(weight.SITE, at['weight']))
        shared_dispatch(rom, previous, old)
    return {'addresses': at, 'runtime_bytes': sum(sizes.values())}


def upgrade_roaming(project):
    from . import native_gimmighoul_roaming as ghoul

    rom = project.rom
    previous, old = tauros._owner(rom)
    form = forms.routes(rom)
    original = shared_dispatch(rom, previous, old)
    roaming = ghoul.routes(rom).get('tag')
    if not original or not roaming or original.get('roaming'):
        raise RomError('Roaming battle weight requires both original battle weights and the wild form')
    sizes = {key: len(blob) for key, blob in _programs(dict.fromkeys(PARTS, GBA_BASE), previous, form['tag'], roaming).items()}
    with rom.transaction('Use Roaming Gimmighoul weight including after Transform'):
        allocations = dict(rom.allocations)
        for part in PARTS:
            start = original[part]-GBA_BASE
            rom.release(start, allocations[start])
        at = {key: GBA_BASE+_allocate_best(rom, sizes[key], 0, len(rom.data))
              for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, data in _programs(at, previous, form['tag'], roaming).items():
            rom.write(at[key]-GBA_BASE, data)
        rom.write(previous['transform']-GBA_BASE, ivy._transform(at['variant'], old['write']))
        rom.write(weight.SITE, tauros._hook(weight.SITE, at['weight']))
        shared_dispatch(rom, previous, old)
    return {'addresses': at, 'runtime_bytes': sum(sizes.values())}


def add_gourgeist(rom, tag):
    from . import native_gourgeist_sizes as gourgeist

    previous, old = tauros._owner(rom)
    form = forms.routes(rom)
    original = shared_dispatch(rom, previous, old)
    roaming = original.get('roaming')
    if not form or not roaming or original.get('gourgeist'):
        raise RomError('Gourgeist weight needs the existing shared alternate weight dispatch')
    sizes = gourgeist.recognize_wild(rom, tag)
    return _write_size_weights(rom, previous, old, original, form['tag'], sizes)


def _write_size_weights(rom, previous, old, original, tag, sizes, moon=0):
    roaming = original['roaming']
    code_sizes = {key: len(data) for key, data in _programs(
        dict.fromkeys(PARTS, GBA_BASE), previous, tag, roaming, sizes, moon).items()}
    allocations = dict(rom.allocations)
    for key in PARTS:
        start = original[key]-GBA_BASE
        rom.release(start, allocations[start])
    at = {key: GBA_BASE+_allocate_best(rom, code_sizes[key], 0, len(rom.data))
          for key in sorted(PARTS, key=code_sizes.get, reverse=True)}
    for key, data in _programs(at, previous, tag, roaming, sizes, moon).items():
        rom.write(at[key]-GBA_BASE, data)
    rom.write(previous['transform']-GBA_BASE, ivy._transform(at['variant'], old['write']))
    rom.write(weight.SITE, tauros._hook(weight.SITE, at['weight']))
    return shared_dispatch(rom, previous, old)


def add_bloodmoon(project):
    from . import native_bloodmoon_ursaluna as bloodmoon, native_gourgeist_sizes as gourgeist

    rom = project.rom
    moon = bloodmoon.routes(rom).get('tag', 0) & ~1
    previous, old = tauros._owner(rom)
    original = shared_dispatch(rom, previous, old)
    if not moon or not original.get('gourgeist') or original.get('bloodmoon'):
        raise RomError('Bloodmoon weight needs the saved Bloodmoon and Gourgeist dispatches')
    sizes = gourgeist.recognize_wild(rom, original['gourgeist'])
    tag = forms.routes(rom)['tag']
    with rom.transaction('Use Bloodmoon Ursaluna’s weight in battle and Transform'):
        return _write_size_weights(rom, previous, old, original, tag, sizes, moon)


def add_pumpkaboo(rom, family_tag):
    from . import native_gourgeist_sizes as gourgeist

    previous, old = tauros._owner(rom)
    original = shared_dispatch(rom, previous, old)
    moon = original.get('bloodmoon')
    if not moon or not original.get('gourgeist') or original.get('pumpkaboo'):
        raise RomError('Pumpkaboo weight needs the existing Gourgeist and Bloodmoon dispatches')
    sizes = gourgeist.recognize_wild(rom, family_tag, family=True)
    return _write_size_weights(rom, previous, old, original, forms.routes(rom)['tag'], sizes, moon)
