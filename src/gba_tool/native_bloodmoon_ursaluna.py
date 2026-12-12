"""Route a saved Bloodmoon Ursaluna through existing permanent-form readers."""

from functools import lru_cache
from hashlib import sha256
import json
import struct

from . import gen9_assets, native_oinkologne_form as oink, native_squawkabilly_plumage as shared
from .adapters import decode_text
from .dragonize import _allocate_best
from .native_ally_abilities import MIND
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


SPECIES, DEX, STORAGE, TAG, WEIGHT = 1061, 901, 0x2A, 0xB106, 3330
BASE_STATS = bytes((113, 70, 120, 52, 135, 65))
CALCULATE, INITIAL, SET_MON_DATA = 0x08068D0D, 0x08069271, 0x0806ACAD
HOOKS = (oink.STATS, oink.LEARNSET, shared.ABILITY)
PARTS = ('stats', 'learn', 'ability')
MAGIC = b'BMOON1\0\0'
DIRECTORY = struct.Struct('<8s7I')
SOURCE = 'src/data/pokemon/species_info/gen_2_families.h'
SOURCE_SHA = '96a6ca09868a7e63f581fc85582af44b4cdf4e1dbbfc96f911f2f0ba8aa0fc9c'
MOVE_SOURCE = 'tools/learnset_helpers/porymoves_files/sv.json'
MOVE_SHA = '4ec94eb25adc33a07f070b310e00c4bf961756c53f48a869968017d26991e2a7'
MOVES = (('MOONLIGHT', 1, 236), ('SCRATCH', 1, 10), ('LEER', 1, 43), ('LICK', 1, 122),
         ('HEADLONG_RUSH', 1, 908), ('FURY_SWIPES', 8, 154), ('PAYBACK', 13, 371), ('HARDEN', 17, 106),
         ('SLASH', 22, 163), ('PLAY_NICE', 25, 589), ('SCARY_FACE', 35, 184), ('REST', 41, 156),
         ('SNORE', 41, 173), ('EARTH_POWER', 48, 414), ('MOONBLAST', 56, 585),
         ('HAMMER_ARM', 64, 359), ('BLOOD_MOON', 70, 988))
LEARNSET = b''.join(struct.pack('<HB', move, level) for _, level, move in MOVES) + b'\0\0\xff'
TM_MOVES = (36, 184, 182, 67, 168, 972, 263, 523, 555, 232, 129, 341, 317, 374, 419, 203,
            241, 240, 91, 280, 421, 34, 7, 9, 8, 214, 402, 661, 156, 157, 269, 14, 759, 441,
            164, 242, 304, 484, 347, 270, 414, 89, 444, 416, 411, 63, 46, 479, 410, 630, 253,
            264, 38, 999)
EGG_MOVES = (187, 370, 68, 238, 242, 38, 313, 210, 232, 400, 69, 281)


@lru_cache(maxsize=1)
def _references():
    source = (gen9_assets.SOURCE_ROOT / SOURCE).read_bytes()
    moves = (gen9_assets.SOURCE_ROOT / MOVE_SOURCE).read_bytes()
    if sha256(source).hexdigest() != SOURCE_SHA or sha256(moves).hexdigest() != MOVE_SHA:
        raise RomError('Bloodmoon reference data differs from the pinned sources')
    form = source.split(b'[SPECIES_URSALUNA_BLOODMOON] =', 1)[1].split(b'.bodyColor', 1)[0]
    profile = json.loads(moves)['URSALUNA_BLOODMOON']
    if (b'{ ABILITY_MINDS_EYE, ABILITY_NONE, ABILITY_NONE }' not in form
            or b'.genderRatio = MON_MALE' not in form
            or profile['LevelMoves'] != [{'Level': level, 'Move': 'MOVE_' + name} for name, level, _ in MOVES]
            or profile['TutorMoves']):
        raise RomError('Bloodmoon pinned identity or level moves differ')
    return profile


def check_teaching_moves(project):
    from . import gen9_learnsets

    profile = _references()
    symbols = dict(zip((name for name in profile['TMMoves'] if name != 'MOVE_TERA_BLAST'), TM_MOVES, strict=True))
    symbols.update(zip(profile['EggMoves'], EGG_MOVES, strict=True))
    if gen9_learnsets.resolve_moves(project, set(symbols), symbols)['resolved'] != symbols:
        raise RomError('Bloodmoon current teaching move identities differ')


def tag_code():
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'ordinary'),
        ('h', 0x8D41), ('ldr', 2, TAG), ('h', 0x4291), ('b', 1, 'ordinary'),
        ('h', 0x2001, 0x4770), ('label', 'ordinary'), ('h', 0x2000, 0x4770),
    ])


def stamp_code():
    # This is only called on the new encounter's untagged generated Pokémon.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x8C21), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'ordinary'),
        ('h', 0x8D61, 0x2900), ('b', 1, 'ordinary'), ('ldr', 1, TAG), ('h', 0x8561, 0x7821, 0x297F),
        ('b', 2, 'male'), ('h', 0x2280, 0x4311, 0x7021),
        ('label', 'male'), ('h', 0x2100, 0x62E1, 0x6321, 0x6361, 0x0020, 0x3028, 0x7001),
        ('bl', 'checksum'), ('h', 0xB081, 0x2200, 0x9200, 0x466A, 0x0020, 0x212E), *_call(SET_MON_DATA),
        ('h', 0xB001, 0x0020), *_call(INITIAL), ('bl', 'checksum'), ('h', 0x0020), *_call(CALCULATE),
        ('h', 0x2001, 0xBD10), ('label', 'ordinary'), ('h', 0x2000, 0xBD10),
        ('label', 'checksum'), ('h', 0x0020, 0x3020, 0x2118, 0x2200),
        ('label', 'checksum_word'), ('h', 0x8803, 0x18D2, 0x3002, 0x3901), ('b', 1, 'checksum_word'),
        ('h', 0x83A2, 0x4770),
        ('label', 'call'), ('h', 0x4718),
    ])


def _stats(fallback, row):
    # The native frame expects the alternate row and its species-adjusted base.
    return _assemble([
        ('h', 0xB401, 0x4640, 0x8C03), ('ldr', 0, SPECIES), ('h', 0x4283), ('b', 1, 'ordinary'),
        ('h', 0x4640, 0x8D40), ('ldr', 3, TAG), ('h', 0x4298), ('b', 1, 'ordinary'),
        ('h', 0xBC01), ('ldr', 3, row), ('ldr', 0, row - 28 * SPECIES),
        ('h', 0x9002, 0x9300, 0x4640), *_jump(GBA_BASE + oink.STATS + 8),
        ('label', 'ordinary'), ('h', 0xBC01), *_jump(fallback),
    ])


def _learn(fallback, row, *, species=SPECIES, marker=TAG):
    return _assemble([
        ('h', 0x8C02), ('ldr', 3, species), ('h', 0x429A), ('b', 1, 'ordinary'),
        ('h', 0x8D42), ('ldr', 3, marker), ('h', 0x429A), ('b', 1, 'ordinary'),
        ('ldr', 0, row), ('h', 0x4770), ('label', 'ordinary'), ('ldr', 3, fallback), ('h', 0x4718),
    ])


def _ability(fallback):
    return _assemble([
        ('ldr', 2, SPECIES), ('h', 0x4294), ('b', 1, 'ordinary'),
        ('h', 0x8D6A), ('ldr', 3, TAG), ('h', 0x429A), ('b', 1, 'ordinary'),
        ('ldr', 0, MIND), ('ldr', 3, oink.LAST_ABILITY), ('h', 0x8018),
        *_jump(GBA_BASE + shared.ABILITY + 12), ('label', 'ordinary'), *_jump(fallback),
    ])


def _rows(rom):
    stats = rom.read(rom.pointer(0x1BC) + 28 * SPECIES, 28)
    dex = rom.read(rom.pointer(0x6D448) + 2 * (SPECIES - 1), 2)
    ability = rom.read(rom.pointer(0x1C0) + 13 * MIND, 13)
    if (rom.sha256 != VERIFIED_SHA256 or stats[:8] != bytes((130, 140, 105, 50, 45, 80, 4, 0))
            or dex != struct.pack('<H', DEX) or decode_text(ability).strip() != '心眼'):
        raise RomError('Native Ursaluna or Mind’s Eye identity differs')
    return BASE_STATS + stats[6:16] + b'\0' + stats[17:], LEARNSET


def _programs(rom, at, old):
    stats, learn = _rows(rom)
    return {
        'tag': tag_code() + stamp_code(),
        'stats': _stats(old[0], at['stats'] + len(_stats(GBA_BASE, GBA_BASE))) + stats,
        'learn': _learn(old[1], at['learn'] + len(_learn(GBA_BASE, GBA_BASE))) + learn,
        'ability': _ability(old[2]) + DIRECTORY.pack(MAGIC, at['tag'],
                          *(at[name] for name in PARTS), *old),
    }


def routes(rom):
    from .native_paldean_wooper import effective_hook as wooper_hook

    raw = wooper_hook(rom, shared.ABILITY, rom.read(shared.ABILITY, 8))
    if raw[:4] != hook(0)[:4]:
        return {}
    ability = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    directory = ability + len(_ability(GBA_BASE))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        return {}
    _, tag, stats, learn, active, *old = DIRECTORY.unpack(rom.read(directory, DIRECTORY.size))
    at = {'tag': tag, 'stats': stats, 'learn': learn, 'ability': active}
    for key, payload in _programs(rom, at, old).items():
        start = at[key] - GBA_BASE
        if (start < 0 or start % 4 or (start, start + len(payload)) not in rom.allocations
                or rom.read(start, len(payload)) != payload):
            raise RomError(f'Bloodmoon owned {key} differs')
    if any(wooper_hook(rom, site, rom.read(site, 8)) != hook(at[key] - GBA_BASE) for site, key in zip(HOOKS, PARTS)):
        raise RomError('Bloodmoon shared dispatch differs')
    return {name: value | 1 for name, value in at.items()} | {'stamp': tag + len(tag_code()) | 1, 'prior': tuple(old)}


def effective_hook(rom, site, current):
    active = routes(rom)
    return hook((active['prior'][HOOKS.index(site)] & ~1) - GBA_BASE) if active else current


def effective_stats_hook(rom, current):
    return effective_hook(rom, oink.STATS, current)


def validate(project):
    try:
        routes(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    from . import gen9_learnsets, native_tauros_form

    rom = project.rom
    _references()
    if routes(rom) or not native_tauros_form.routes(rom) or not shared.has_roaming_ability(rom):
        raise RomError('Bloodmoon requires the existing saved form readers')
    symbols = {'MOVE_' + name: move for name, _, move in MOVES}
    if gen9_learnsets.resolve_moves(project, set(symbols), symbols)['resolved'] != symbols:
        raise RomError('Bloodmoon current native move identities differ')
    previous = tuple(GBA_BASE + rom.pointer(site + 4) for site in HOOKS)
    if any(rom.read(site, 8) != hook((prior & ~1) - GBA_BASE) for site, prior in zip(HOOKS, previous)):
        raise RomError('Bloodmoon requires the exact prior runtime dispatch')
    sizes = {name: len(program) for name, program in _programs(rom, dict.fromkeys(('tag', *PARTS), GBA_BASE), previous).items()}
    with rom.transaction('Add Bloodmoon saved stats, ability and level moves'):
        at = {name: GBA_BASE + _allocate_best(rom, sizes[name], 0, len(rom.data))
              for name in sorted(sizes, key=sizes.get, reverse=True)}
        for name, program in _programs(rom, at, previous).items():
            rom.write(at[name] - GBA_BASE, program)
        for site, name in zip(HOOKS, PARTS):
            rom.write(site, hook(at[name] - GBA_BASE))
        result = routes(rom)
        if not native_tauros_form.routes(rom) or not shared.has_roaming_ability(rom):
            raise RomError('Bloodmoon failed to retain the existing shared routes')
    return result | {'runtime_bytes': sum(sizes.values())}
