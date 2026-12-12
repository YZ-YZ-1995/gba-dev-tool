"""Add permanent Paldean Tauros breeds using the native BoxPokemon record."""

from hashlib import sha256
import struct

from . import (gen9_assets, native_cud_chew, native_gen9_battle_weights as weight,
               native_ivy_cudgel_transform as ivy,
               native_ogerpon_masks as masks, native_oinkologne_form as oink,
               native_raging_bull as bull, native_zero_to_hero as party)
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

SPECIES, TAG_AT, TAG_PREFIX = 128, 42, 0xA800
TYPES = bytes((0, 1, 10, 11))
BASE_STATS = bytes((75, 110, 105, 100, 30, 70))
WEIGHTS = struct.pack('<4H', 0, 1150, 850, 1100)
NORMAL_HIDDEN, CUD_CHEW = 125, native_cud_chew.ABILITY
ENTRY, MENU, MOVE = masks.FORM, masks.MENU, masks.MOVE_TYPE
WILD_AREAS = ((35, 9), (36, 25), (36, 27))
LEARN_LEVELS = (1, 1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60)
BASIC_LEARNSET = (33, 39, 526, 24, 372, 29, 184, 428, bull.MOVE, 156, 207, 37, 38, 370)
BREED_MOVES = ((372, 38), (488, 394), (453, 913))
LEGAL = 0x1F019E4
LEGAL_BEFORE = bytes.fromhex('af4b20881b688100cf58')
LEGAL_TABLE = 0x0806E3B4
SOURCES = {
    'src/data/pokemon/species_info/gen_1_families.h': '17a6eaa188036905ecb88b2aeb69d27a46dd035bb33ed4de8b81a02bcc411f1e',
    'src/data/pokemon/level_up_learnsets/gen_9.h': 'c589a8fbc87fe6f1dc641321d2559926f82e218666bdcb3293c1e49c040af23a',
}
HOOKS = {ENTRY: 'entry', MOVE: 'damage', MENU: 'menu', weight.SITE: 'weight', oink.STATS: 'stats_route',
         oink.LEARNSET: 'learn', ivy.HOOK: 'transform', LEGAL: 'legal'}
OLD = ('entry', 'damage', 'menu', 'weight', 'stats_route', 'learn', 'transform', 'variant', 'write')
PARTS = ('tag', 'types', 'weights', 'active', 'entry', 'damage', 'menu', 'weight', 'stats', 'stats_route',
         'learn1', 'learn2', 'learn3', 'learn_directory', 'learn', 'stamp', 'wild', 'copy', 'transform', 'legal')
MAGIC = b'TAUROS1\0'
DIRECTORY = struct.Struct('<' + str(len(PARTS) + len(OLD)) + 'I')


def tag_code():
    # r0 Pokémon* -> breed 0-3. Full halfword match is independent of PID/OT.
    return _assemble([
        ('h', 0x8C01, 0x2900 | SPECIES), ('b', 1, 'base'),
        ('h', 0x8D40), ('ldr', 1, TAG_PREFIX + 1), ('h', 0x1A40, 0x2802),
        ('b', 8, 'base'), ('h', 0x3001, 0x4770),
        ('label', 'base'), ('h', 0x2000, 0x4770),
    ])


def variant_code(tag, *, species=SPECIES):
    # r0 active battler, r1 nonzero for an original switch-in. The fresh copy
    # has not initialized status2 yet. Return breed and r1 BattlePokemon*.
    return _assemble([
        ('h', 0xB570, 0x2803), ('b', 8, 'base'), ('h', 0x0004, 0x000E, 0x2558, 0x4365),
        ('ldr', 0, masks.MONS), ('h', 0x182D, 0x8828, 0x2800 | species), ('b', 1, 'base'),
        ('h', 0x2E00), ('b', 1, 'fresh'),
        ('h', 0x6D28), ('ldr', 1, party.TRANSFORMED), ('h', 0x4208), ('b', 1, 'copied'),
        ('label', 'fresh'),
        ('h', 0x0062), ('ldr', 0, party.INDEXES), ('h', 0x5A86, 0x2E05), ('b', 8, 'base'),
        ('h', 0x0020), *_call(party.GET_SIDE), ('h', 0x2800), ('b', 0, 'player'),
        ('ldr', 1, party.ENEMY), ('b', 14, 'lookup'), ('label', 'player'), ('ldr', 1, party.PLAYER),
        ('label', 'lookup'), ('h', 0x2064, 0x4370, 0x1840), *_call(tag),
        ('b', 14, 'done'),
        # Ogerpon and Tauros cannot occupy the same battler. Keep their copied
        # form in the same two high bits, exactly as Ivy Cudgel already does.
        ('label', 'copied'), ('ldr', 0, ivy.HEAP), ('h', 0x6800, 0x2800), ('b', 0, 'base'),
        ('ldr', 1, ivy.CACHE), ('h', 0x5842, 0x40E2, 0x2000), ('ldr', 1, ivy.LOW),
        ('h', 0x420A), ('b', 0, 'high'), ('h', 0x2001),
        ('label', 'high'), ('ldr', 1, ivy.HIGH), ('h', 0x420A), ('b', 0, 'done'), ('h', 0x3002),
        ('label', 'done'), ('h', 0x0029, 0xBD70), ('label', 'base'), ('h', 0x2000, 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def entry_code(variant, stock, types):
    # Stock callee preserves Ogerpon and writes the full resolved ability.
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 0, masks.ACTIVE), ('h', 0x7800, 0x2101), *_call(variant),
        ('h', 0x2800), ('b', 0, 'stock'), ('h', 0x2201, 0x3121, 0x700A),
        ('ldr', 2, types), ('h', 0x5C10, 0x7048, 0x2C00 | NORMAL_HIDDEN), ('b', 1, 'stock'),
        ('ldr', 4, CUD_CHEW),
        ('label', 'stock'), ('h', 0x0020), *_call(stock), ('h', 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def move_code(variant, stock, types):
    return _assemble([
        ('h', 0xB510), ('ldr', 0, masks.CURRENT), ('h', 0x8800), ('ldr', 1, bull.MOVE),
        ('h', 0x4288), ('b', 1, 'stock'), ('ldr', 3, masks.DYNAMIC), ('h', 0x681B, 0x7CDC, 0x233F, 0x421C),
        ('b', 1, 'stock'), ('ldr', 0, masks.ATTACKER), ('h', 0x7800, 0x2100), *_call(variant),
        ('h', 0x2800), ('b', 0, 'stock'), ('ldr', 1, types), ('h', 0x5C08, 0xBD10),
        ('label', 'stock'), *_call(stock), ('h', 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def menu_code(variant, stock, types):
    return _assemble([
        ('h', 0xB507), ('ldr', 1, bull.MOVE), ('h', 0x428A), ('b', 1, 'stock'),
        ('h', 0x7828, 0x2100), *_call(variant), ('h', 0x2800), ('b', 0, 'stock'),
        ('ldr', 1, types), ('h', 0x5C0B, 0xBC07, 0x001A, 0xBC08, 0x469E),
        ('ldr', 3, GBA_BASE + MENU + 11), ('h', 0x4718),
        ('label', 'stock'), ('h', 0xBC07, 0xBC08, 0x469E), ('ldr', 3, stock | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def weight_code(variant, stock, weights):
    # Mode r4 and saved return identify the battle-only caller. Resume
    # before the engine applies Heavy/Light Metal, Float Stone and Autotomize.
    return _assemble([
        ('b', 1, 'stock'), ('h', 0x2800 | SPECIES), ('b', 1, 'stock'),
        ('h', 0x9B01), ('ldr', 2, weight.LOOKUP_RETURN), ('h', 0x4293), ('b', 1, 'stock'),
        ('h', 0xB401, 0x0028, 0x2100), *_call(variant), ('h', 0x2800), ('b', 0, 'restore'),
        ('h', 0xB001, 0x0040), ('ldr', 3, weights), ('h', 0x5A18),
        ('ldr', 3, 0x09D4B125), ('h', 0x4718),
        ('label', 'restore'), ('h', 0xBC01), ('label', 'stock'), ('h', 0x2C01),
        ('ldr', 3, stock | 1), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def copied_variant_code(variant, stock):
    return _assemble([
        ('h', 0x2803), ('b', 8, 'stock'), ('h', 0x2258, 0x4342),
        ('ldr', 1, masks.MONS), ('h', 0x5A52, 0x2A00 | SPECIES), ('b', 1, 'stock'),
        ('h', 0x2100), ('ldr', 3, variant | 1), ('h', 0x4718),
        ('label', 'stock'), ('ldr', 3, stock | 1), ('h', 0x4718),
    ])


def stats_code(stock, row):
    # Preserve the original stat frame. Only the selected base row differs.
    resume = GBA_BASE + oink.STATS + 8
    fallback = _jump(stock) if stock else [('h', 0x1AA3, 0x009B, 0x4463, 0x9300, 0x4640), *_jump(resume)]
    return _assemble([
        ('h', 0xB401, 0x4640, 0x8C03, 0x2B00 | SPECIES), ('b', 1, 'stock'),
        ('h', 0x8D40), ('ldr', 3, TAG_PREFIX + 1), ('h', 0x1AC0, 0x2802), ('b', 8, 'stock'),
        ('h', 0xBC01), ('ldr', 3, row), ('ldr', 0, row - 28*SPECIES),
        ('h', 0x9002, 0x9300, 0x4640), *_jump(resume),
        ('label', 'stock'), ('h', 0xBC01), *fallback,
    ])


def learnsets():
    rows = []
    for early, late in BREED_MOVES:
        moves = list(BASIC_LEARNSET)
        moves[4], moves[12] = early, late
        rows.append(b''.join(struct.pack('<HB', move, level) for move, level in zip(moves, LEARN_LEVELS))
                    + b'\0\0\xff')
    return rows


def learnset_code(tag, rows, old=0):
    # Both new and original Tauros records share one stock move selector ABI.
    native = [('ldr', 3, old | 1), ('h', 0x4718)] if old else [
        ('h', 0x8C02), ('ldr', 3, oink.LEARNSET_TABLE), ('h', 0x681B, 0x0092, 0x58D0, 0x4770)]
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(tag), ('h', 0x2800), ('b', 0, 'stock'),
        ('h', 0x3801, 0x0080), ('ldr', 1, rows), ('h', 0x5808, 0xBD10),
        ('label', 'stock'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E), *native,
        ('label', 'call'), ('h', 0x4718),
    ])


def stamp_record_code():
    # r0 newly created Pokémon*, r1 breed. Regenerate moves after stamping
    # the breed so the original task uses the appended form's learnset.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x8C20, 0x2800 | SPECIES), ('b', 1, 'done'),
        ('h', 0x8D60, 0x2800), ('b', 1, 'done'),
        ('h', 0x1E48, 0x2802), ('b', 8, 'done'), ('ldr', 1, TAG_PREFIX + 1),
        ('h', 0x1840, 0x8560, 0x2000, 0x62E0, 0x6320, 0x6360, 0x0021, 0x3120, 0x2218),
        ('label', 'sum'), ('h', 0x880B, 0x18C0, 0x3102, 0x3A01), ('b', 1, 'sum'),
        ('h', 0x83A0, 0x0020), *_call(0x08068D0C),
        ('h', 0x0020), *_call(0x08069270),
        ('label', 'done'), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def wild_code(stamp):
    # Retain the unmodified normal encounters and one quarter of Tauros on
    # these maps. The existing PID supplies the roll without another RNG draw.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x8C20, 0x2800 | SPECIES), ('b', 1, 'done'),
        ('h', 0x6820, 0x0F80), ('b', 0, 'done'), ('ldr', 0, 0x03005D8C), ('h', 0x6800, 0x2800),
        ('b', 0, 'done'), ('h', 0x8880, 0x2100),
        *[instruction for group, map_id in WILD_AREAS for instruction in (
            ('ldr', 2, group | (map_id << 8)), ('h', 0x3101, 0x4290), ('b', 0, 'matched'))],
        ('b', 14, 'done'), ('label', 'matched'), ('h', 0x0020), *_call(stamp),
        ('label', 'done'), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _legal_code(tag, rows):
    # r5 is the saved mon and r2 the native level. Keep the original legality
    # rows for every non-breed record, including previously saved Oinkologne.
    return _assemble([
        ('h', 0xB504, 0x0028), *_call(tag), ('h', 0x2800), ('b', 0, 'stock'),
        ('h', 0x3801, 0x0080), ('ldr', 1, rows), ('h', 0x580F), ('b', 14, 'done'),
        ('label', 'stock'), ('ldr', 3, LEGAL_TABLE), ('h', 0x681B, 0x8820, 0x0081, 0x58CF),
        ('label', 'done'), ('h', 0xBC04, 0xBC08, 0x469E, 0x8820),
        ('ldr', 3, GBA_BASE + LEGAL + len(LEGAL_BEFORE) + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _programs(rom, at, old):
    original = rom.read(rom.pointer(0x1BC) + 28*SPECIES, 28)
    packed = DIRECTORY.pack(*(at[k] for k in PARTS), *(old[k] for k in OLD))
    moves = dict(zip(('learn1', 'learn2', 'learn3'), learnsets()))
    return {
        'tag': tag_code(), 'types': TYPES, 'weights': WEIGHTS, 'active': variant_code(at['tag']),
        'entry': entry_code(at['active'], old['entry'], at['types']),
        'damage': move_code(at['active'], old['damage'], at['types']),
        'menu': menu_code(at['active'], old['menu'], at['types']),
        'weight': weight_code(at['active'], old['weight'], at['weights']),
        'stats': BASE_STATS + original[6:], 'stats_route': stats_code(old['stats_route'], at['stats']),
        **moves, 'learn_directory': struct.pack('<3I', *(at[name] for name in moves)),
        'learn': learnset_code(at['tag'], at['learn_directory'], old['learn']),
        'stamp': stamp_record_code(), 'wild': wild_code(at['stamp']),
        'copy': copied_variant_code(at['active'], old['variant']),
        'transform': ivy._transform(at['copy'], old['write']),
        'legal': _legal_code(at['tag'], at['learn_directory']) + MAGIC + packed,
    }


def _hook(site, at):
    if site == ivy.HOOK:
        return struct.pack('<I', at+1)
    return masks._hook(at) + (b'\xc0\x46' if site == LEGAL else b'')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[LEGAL:LEGAL+len(LEGAL_BEFORE)] != LEGAL_BEFORE
            or any(sha256((gen9_assets.SOURCE_ROOT / name).read_bytes()).hexdigest() != expected
                   for name, expected in SOURCES.items())):
        raise RomError('Paldean Tauros requires the reviewed move reader and species data')
    if not rom._writable(LEGAL, LEGAL+len(LEGAL_BEFORE)):
        rom.authorize(LEGAL, LEGAL+len(LEGAL_BEFORE), 'Read Paldean Tauros level moves during save validation')
    from . import native_tauros_teaching
    native_tauros_teaching.authorize(rom)


def _owner(rom):
    if rom.read(LEGAL, len(LEGAL_BEFORE)) == LEGAL_BEFORE:
        return {}, {}
    start = rom.pointer(LEGAL+4)-1
    directory = start + len(_legal_code(0, 0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Paldean Tauros runtime directory differs')
    pointers = DIRECTORY.unpack(rom.read(directory+len(MAGIC), DIRECTORY.size))
    at = dict(zip(PARTS, pointers[:len(PARTS)]))
    old = dict(zip(OLD, pointers[len(PARTS):]))
    programs = _programs(rom, at, old)
    from .native_rare_evolution_battle import shared_dispatch
    shared = shared_dispatch(rom, at, old)
    from .native_gimmighoul_roaming import stats_hook as roaming_stats_hook
    from .native_bloodmoon_ursaluna import effective_hook as bloodmoon_hook
    from .native_paldean_wooper import effective_hook as wooper_hook

    if shared:
        programs['transform'] = ivy._transform(shared.get('transform_variant', shared['variant']), old['write'])
    for name, payload in programs.items():
        pos = at[name]-GBA_BASE
        if pos % 4 or (pos, pos+len(payload)) not in rom.allocations or rom.read(pos, len(payload)) != payload:
            raise RomError(f'Paldean Tauros owned {name} differs')
    for site, name in HOOKS.items():
        expected = _hook(site, shared['weight'] if shared and site == weight.SITE else at[name])
        if site == oink.STATS:
            expected = roaming_stats_hook(rom, at[name])
        actual = rom.read(site, len(expected))
        if site == oink.LEARNSET:
            actual = bloodmoon_hook(rom, site, actual)
        if site == ENTRY:
            actual = wooper_hook(rom, site, actual)
        if actual != expected:
            raise RomError('Paldean Tauros dispatch differs')
    return at, old


def routes(rom):
    return _owner(rom)[0]


def saved_hook(rom, site):
    live = rom.read(site, 4 if site == ivy.HOOK else 8)
    old = _owner(rom)[1]
    return _hook(site, old[HOOKS[site]]) if old else live


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if routes(rom):
        raise RomError('Paldean Tauros form support is already installed')
    base_mask, _ = masks._owner(rom)
    base_ivy = ivy._owner(rom)
    base_oink = oink._owner(rom)
    if not base_oink or not ivy.approved_references(rom):
        raise RomError('Paldean Tauros requires shared move and statistic readers')
    old = {'entry': base_mask['form'], 'damage': base_mask['move_type'],
           'menu': GBA_BASE + masks._menu_owner(rom, base_mask['lookup']),
           'weight': GBA_BASE + weight._owner(rom),
           'stats_route': GBA_BASE+base_oink[oink.STATS], 'learn': GBA_BASE+base_oink[oink.LEARNSET],
           'transform': base_ivy['transform'], 'variant': base_ivy['variant'], 'write': base_ivy['write']}
    sizes = {key: len(blob) for key, blob in _programs(rom, dict.fromkeys(PARTS, GBA_BASE), old).items()}
    with rom.transaction('Add permanent Paldean Tauros forms with their battle types and level moves'):
        at = {key: GBA_BASE + _allocate_best(rom, sizes[key], 0, len(rom.data))
              for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, blob in _programs(rom, at, old).items():
            rom.write(at[key]-GBA_BASE, blob)
        for site, key in HOOKS.items():
            rom.write(site, _hook(site, at[key]))
        _owner(rom)
    return {'addresses': at, 'runtime_bytes': sum(sizes.values()), 'wild_areas': WILD_AREAS}


