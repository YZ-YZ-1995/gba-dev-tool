"""Keep Pumpkaboo and Gourgeist sizes on their native species IDs."""

from hashlib import sha256
import struct

from . import native_oinkologne_form as oink
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump, hook


SPECIES, DEX, TAG = 764, 711, 0x6741
PUMPKABOO, PUMPKABOO_DEX, PUMPKABOO_HABITAT = 763, 710, (0, 36)
PUMPKABOO_TABLE, PUMPKABOO_SLOT, PUMPKABOO_LEVELS = 0x5513E0, 1, (28, 42)
HABITAT, TABLE, SLOT, STOCK, LEVELS = (24, 16), 0x551534, 5, 377, (23, 38)
FIELD = TABLE + 4*SLOT + 2
BASE_STATS = bytes((65, 90, 122, 84, 58, 75))
SIZES = ((55, 85, 122, 99, 58, 75), (75, 95, 122, 69, 58, 75), (85, 100, 122, 54, 58, 75))
WEIGHTS = struct.pack('<4H', 125, 95, 140, 390)
PUMPKABOO_BASE = bytes((49, 66, 70, 51, 44, 55))
PUMPKABOO_SIZES = ((44, 66, 70, 56, 44, 55), (54, 66, 70, 46, 44, 55), (59, 66, 70, 41, 44, 55))
PUMPKABOO_WEIGHTS = struct.pack('<4H', 50, 35, 75, 150)
SAVE_BLOCK, CALCULATE = 0x03005D8C, 0x08068D0D
SOURCE_SHA = 'c3fa6a32b8b56f4aee9c597d5e580fc2fa7c5d01136be39743dd6b85db380d3c'
WILD_MAGIC, WILD_DIRECTORY = b'GOURWLD1', struct.Struct('<8s4I')
FAMILY_WILD_MAGIC = b'GOURWLD2'
STATS_MAGIC, STATS_DIRECTORY = b'GOURSTA1', struct.Struct('<8sI')
PUMPKABOO_STATS_MAGIC = b'PUMPSTA1'


def tag_code(family=False):
    species_check = [('ldr', 2, PUMPKABOO), ('h', 0x1A89, 0x2901), ('b', 8, 'average')] if family else [
        ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'average')]
    return _assemble([
        ('h', 0x8C01), *species_check,
        ('h', 0x8D40), ('ldr', 1, TAG), ('h', 0x1A40, 0x2802), ('b', 8, 'average'),
        ('h', 0x3001, 0x4770), ('label', 'average'), ('h', 0x2000, 0x4770),
    ])


def wild_code(family=False):
    # Use the two high PID bits on this site only, keeping the default size and RNG sequence.
    if family:
        location = [
            ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 0, 'gourgeist'),
            ('h', 0x3A01, 0x4291), ('b', 1, 'done'),
            ('ldr', 3, PUMPKABOO_HABITAT[0] | PUMPKABOO_HABITAT[1] << 8), ('b', 14, 'check_map'),
            ('label', 'gourgeist'), ('ldr', 3, HABITAT[0] | HABITAT[1] << 8), ('label', 'check_map'),
        ]
        compare_map = [('h', 0x4299)]
    else:
        location = [('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'done')]
        compare_map = [('ldr', 2, HABITAT[0] | HABITAT[1] << 8), ('h', 0x4291)]
    return _assemble([
        ('h', 0x8C01), *location,
        ('h', 0x8D41, 0x2900), ('b', 1, 'done'), ('ldr', 1, SAVE_BLOCK), ('h', 0x6809, 0x2900),
        ('b', 0, 'done'), ('h', 0x8889), *compare_map,
        ('b', 1, 'done'), ('h', 0x6801, 0x0F89), ('b', 0, 'done'),
        ('ldr', 2, TAG - 1), ('h', 0x1889, 0x8541, 0x8B82, 0x1852, 0x8382),
        ('ldr', 3, CALCULATE), ('h', 0x4718), ('label', 'done'), ('h', 0x4770),
    ])


def stats_code(fallback, rows, species=SPECIES):
    # r8 is the saved mon. Keep the native stat frame and substitute one complete species row.
    return _assemble([
        ('h', 0xB401, 0x4640, 0x8C03), ('ldr', 0, species), ('h', 0x4283), ('b', 1, 'average'),
        ('h', 0x4640, 0x8D40), ('ldr', 3, TAG), ('h', 0x1AC0, 0x2802), ('b', 8, 'average'),
        ('h', 0x0003, 0xBC01, 0x00D8, 0x1AC0, 0x0080), ('ldr', 3, rows), ('h', 0x18C3, 0x9300),
        ('ldr', 0, (-28*species) & 0xffffffff), ('h', 0x1818, 0x9002, 0x4640),
        *_jump(GBA_BASE + oink.STATS + 8),
        ('label', 'average'), ('h', 0xBC01), *_jump(fallback),
    ])


def _stats_payload(rom, at, previous, species=SPECIES):
    pump = species == PUMPKABOO
    base = rom.read(rom.pointer(0x1BC) + 28*species, 28)
    if base[:6] != (PUMPKABOO_BASE if pump else BASE_STATS) or base[6:8] != bytes((7, 12)):
        raise RomError(f'The original Average size row differs for species {species}')
    code = stats_code(previous, at + len(stats_code(0, 0, species)), species)
    rows = b''.join(bytes(size) + base[6:] for size in (PUMPKABOO_SIZES if pump else SIZES))
    return code + rows + STATS_DIRECTORY.pack(PUMPKABOO_STATS_MAGIC if pump else STATS_MAGIC, previous)


def _stats_owner(rom, address, species):
    start = address - GBA_BASE
    end = dict(rom.allocations).get(start, start)
    magic = PUMPKABOO_STATS_MAGIC if species == PUMPKABOO else STATS_MAGIC
    if end - start < STATS_DIRECTORY.size or rom.read(end - STATS_DIRECTORY.size, 8) != magic:
        return 0
    _, previous = STATS_DIRECTORY.unpack(rom.read(end - STATS_DIRECTORY.size, STATS_DIRECTORY.size))
    code = _stats_payload(rom, address, previous, species)
    if start % 4 or end != start + len(code) or rom.read(start, len(code)) != code:
        raise RomError(f'Size statistic owner differs for species {species}')
    return previous


def effective_stats_hook(rom, current):
    """Return the verified preceding hook when a size wrapper is installed."""
    if current[:4] != hook(0)[:4]:
        return current
    address, = struct.unpack_from('<I', current, 4)
    previous = _stats_owner(rom, address - 1, SPECIES)
    if not previous:
        return current
    return hook((_stats_owner(rom, previous, PUMPKABOO) or previous) - GBA_BASE)


def recognize_wild(rom, address, family=False):
    start = address - GBA_BASE
    weight_address = address + len(tag_code(family)) + len(wild_code(family))
    code = tag_code(family) + wild_code(family) + WEIGHTS + (PUMPKABOO_WEIGHTS if family else b'')
    if (start % 4 or (start, start + len(code)) not in rom.allocations or rom.read(start, len(code)) != code
            or rom.read(rom.pointer(0x6D448) + 2*(SPECIES - 1), 2) != struct.pack('<H', DEX)):
        raise RomError('Gourgeist size tag program or species differs')
    result = {'tag': address, 'wild': address + len(tag_code(family)), 'weights': weight_address}
    if family:
        if rom.read(rom.pointer(0x6D448) + 2*(PUMPKABOO - 1), 2) != struct.pack('<H', PUMPKABOO_DEX):
            raise RomError('Pumpkaboo species identity differs')
        result['pump_weights'] = weight_address + len(WEIGHTS)
    return result


def _references(family=False):
    from .native_rare_evolution_forms import SOURCES

    raw = (SOURCES / 'gen_6_families.h').read_bytes()
    if sha256(raw).hexdigest() != SOURCE_SHA:
        raise RomError('Pinned Gourgeist size source differs')
    source = raw.decode('utf8')
    fields = ('baseHP', 'baseAttack', 'baseDefense', 'baseSpeed', 'baseSpAttack', 'baseSpDefense')
    species = 'PUMPKABOO' if family else 'GOURGEIST'
    stat_rows = (PUMPKABOO_BASE, *PUMPKABOO_SIZES) if family else (BASE_STATS, *SIZES)
    weights = PUMPKABOO_WEIGHTS if family else WEIGHTS
    for form, stats, weight in zip(('AVERAGE', 'SMALL', 'LARGE', 'SUPER'), stat_rows,
                                   struct.unpack('<4H', weights), strict=True):
        body = source.split(f'[SPECIES_{species}_{form}]', 1)[1].split('\n    [SPECIES_', 1)[0]
        expected = [f'.weight = {weight},', 'MON_TYPES(TYPE_GHOST, TYPE_GRASS)',
                    'ABILITY_PICKUP, ABILITY_FRISK, ABILITY_INSOMNIA',
                    f's{species.title()}LevelUpLearnset', f's{species.title()}TeachableLearnset']
        if family:
            expected.append(f'{{EVO_TRADE, 0, SPECIES_GOURGEIST_{form}}}')
        if (any(text not in body for text in expected)
                or any(f'.{name}={value},' not in ''.join(body.split()) for name, value in zip(fields, stats))):
            raise RomError(f'Pinned {species} {form} data differs')


def _placement(project, current):
    from .native_dlc_end_encounters import _slot

    row = _slot(project, FIELD, SLOT, HABITAT, LEVELS, STOCK, current)
    if not any(i != SLOT and value == STOCK for i, value in enumerate(project.wild_encounters._species(row))):
        raise RomError('Gourgeist habitat would remove native Dusclops')


def _pumpkaboo_route(project):
    rom = project.rom
    row = project.wild_encounters._tables.get(PUMPKABOO_TABLE)
    data = rom.read(PUMPKABOO_TABLE + 4*PUMPKABOO_SLOT, 4)
    evolution = struct.pack('<BBHHH', 5, 0, 0, SPECIES, 0) + bytes(32)
    if (not row or row['maps'] != [PUMPKABOO_HABITAT]
            or data != struct.pack('<BBH', *PUMPKABOO_LEVELS, PUMPKABOO)
            or rom.read(rom.pointer(0x6D140) + 40*PUMPKABOO, 40) != evolution):
        raise RomError('The original Route 121 Pumpkaboo or its trade evolution differs')


def validate(project):
    from . import native_bloodmoon_ursaluna as moon
    from . import native_rare_evolution_battle as weight, native_tauros_form as tauros

    rom = project.rom
    try:
        routes = _routes(rom)
        if not routes:
            return []
        _placement(project, SPECIES)
        current = moon.effective_stats_hook(rom, rom.read(oink.STATS, 8))
        stat, = struct.unpack_from('<I', current, 4)
        prior_stats = _stats_owner(rom, stat - 1, SPECIES)
        if not prior_stats:
            raise RomError('Gourgeist statistic lookup is absent')
        battle = weight.shared_dispatch(rom, *tauros._owner(rom))
        if battle.get('gourgeist') != routes['tag']:
            raise RomError('Gourgeist battle weight lookup is absent')
        if 'pump_weights' in routes:
            _pumpkaboo_route(project)
            if not _stats_owner(rom, prior_stats, PUMPKABOO) or battle.get('pumpkaboo') != routes['tag']:
                raise RomError('Pumpkaboo statistic or battle weight lookup is absent')
        elif _stats_owner(rom, prior_stats, PUMPKABOO) or battle.get('pumpkaboo'):
            raise RomError('Pumpkaboo size encounters are absent')
    except (RomError, ValueError, struct.error, KeyError, IndexError) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def _routes(rom):
    from . import native_squawkabilly_plumage as shared

    if rom.read(shared.WILD_RETURN, 8) == shared.BEFORE[shared.WILD_RETURN]:
        return {}
    return shared._wild_owner(rom, shared._tauros(rom)[0])[1].get('gourgeist', {})


def install(project):
    from . import native_bloodmoon_ursaluna as moon, native_squawkabilly_plumage as shared
    from .native_rare_evolution_battle import add_gourgeist

    rom = project.rom
    _references()
    _placement(project, STOCK)
    current = rom.read(oink.STATS, 8)
    if rom.sha256 != VERIFIED_SHA256 or moon.effective_stats_hook(rom, current) != current or _routes(rom):
        raise RomError('Gourgeist sizes need the verified prior statistic and wild form owners')
    previous = rom.pointer(oink.STATS + 4) - 1 + GBA_BASE
    tauros, _ = shared._tauros(rom)
    old_wild, routes = shared._wild_owner(rom, tauros)
    if 'roaming' not in routes:
        raise RomError('Gourgeist needs the existing shared wild form chain')
    tea = routes['tea']
    roaming = routes['roaming']
    mark = tag_code() + wild_code() + WEIGHTS
    with rom.transaction('Add three saved Gourgeist sizes at Mt. Pyre'):
        rom.release(old_wild, dict(rom.allocations)[old_wild])
        tag = GBA_BASE + _allocate_best(rom, len(mark), 0, len(rom.data))
        stat = GBA_BASE + _allocate_best(rom, len(_stats_payload(rom, GBA_BASE, previous)), 0, len(rom.data))
        stamp = shared._stamp(tauros, routes['wild'], tea, roaming['wild'], tag + len(tag_code()))
        stamp += WILD_DIRECTORY.pack(WILD_MAGIC, routes['tag'], tea, roaming['tag'], tag)
        wild = _allocate_best(rom, len(stamp), 0, len(rom.data))
        rom.write(tag - GBA_BASE, mark)
        rom.write(stat - GBA_BASE, _stats_payload(rom, stat, previous))
        rom.write(wild, stamp)
        rom.write(shared.WILD_RETURN, hook(wild))
        rom.write(oink.STATS, hook(stat - GBA_BASE))
        rom.write(FIELD, struct.pack('<H', SPECIES))
        battle = add_gourgeist(rom, tag)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'habitat': HABITAT, 'levels': LEVELS, 'tag': tag, 'stats': stat,
            'battle': battle, 'variants': len(SIZES)}


def install_pumpkaboo(project):
    from . import native_bloodmoon_ursaluna as moon, native_squawkabilly_plumage as shared
    from .native_rare_evolution_battle import add_pumpkaboo

    rom = project.rom
    _references(family=True)
    _pumpkaboo_route(project)
    tauros, _ = shared._tauros(rom)
    old_wild, existing = shared._wild_owner(rom, tauros)
    prior_gourgeist = existing.get('gourgeist', {})
    if not prior_gourgeist or 'pump_weights' in prior_gourgeist or not moon.routes(rom):
        raise RomError('Pumpkaboo needs the existing Gourgeist and Bloodmoon form owners')
    gourgeist_stats, = struct.unpack_from('<I', moon.effective_stats_hook(rom, rom.read(oink.STATS, 8)), 4)
    gourgeist_stats -= 1
    original_stats = _stats_owner(rom, gourgeist_stats, SPECIES)
    if not original_stats:
        raise RomError('Pumpkaboo needs the original Gourgeist statistic owner')
    mark = tag_code(True) + wild_code(True) + WEIGHTS + PUMPKABOO_WEIGHTS
    with rom.transaction('Keep the size of Route 121 Pumpkaboo through native evolution'):
        allocations = dict(rom.allocations)
        rom.release(old_wild, allocations[old_wild])
        tag = GBA_BASE + _allocate_best(rom, len(mark), 0, len(rom.data))
        stat_size = len(_stats_payload(rom, GBA_BASE, original_stats, PUMPKABOO))
        stat = GBA_BASE + _allocate_best(rom, stat_size, 0, len(rom.data))
        prior_roaming = existing['roaming']
        stamp = shared._stamp(tauros, existing['wild'], existing['tea'], prior_roaming['wild'],
                              tag + len(tag_code(True)))
        stamp += WILD_DIRECTORY.pack(FAMILY_WILD_MAGIC, existing['tag'], existing['tea'], prior_roaming['tag'], tag)
        wild = _allocate_best(rom, len(stamp), 0, len(rom.data))
        rom.write(tag - GBA_BASE, mark)
        rom.write(stat - GBA_BASE, _stats_payload(rom, stat, original_stats, PUMPKABOO))
        rom.write(wild, stamp)
        rom.write(shared.WILD_RETURN, hook(wild))
        rom.write(gourgeist_stats - GBA_BASE, _stats_payload(rom, gourgeist_stats, stat))
        battle = add_pumpkaboo(rom, tag)
        old_tag = prior_gourgeist['tag'] - GBA_BASE
        rom.release(old_tag, allocations[old_tag])
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'habitat': PUMPKABOO_HABITAT, 'levels': PUMPKABOO_LEVELS, 'tag': tag,
            'stats': stat, 'battle': battle, 'variants': len(PUMPKABOO_SIZES)}
