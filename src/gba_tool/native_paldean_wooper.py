"""Project a tagged Wooper into the native Paldean battle and evolution paths."""

from functools import lru_cache
from hashlib import sha256
import struct

from . import gen9_assets, native_bloodmoon_ursaluna as moon, native_oinkologne_form as oink
from . import native_ogerpon_masks as masks, native_rare_evolution_forms as rare
from . import native_squawkabilly_plumage as shared, native_tauros_form as tauros
from . import native_paldean_wooper_teaching as teaching
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


SPECIES, STORAGE, TAG = teaching.SPECIES, teaching.STORAGE, teaching.TAG
QUAGSIRE, CLODSIRE, POISON_POINT, WEIGHT = 195, 1274, 38, 110
EVOLUTION = 0x6D098
EVOLUTION_BEFORE = bytes.fromhex('004b18472d55f009')
HOOKS = {'ability': shared.ABILITY, 'learn': oink.LEARNSET, 'entry': masks.FORM,
         'evolve': EVOLUTION, 'clear': rare.SITE}
PARTS = ('tag', 'stamp', 'active', *HOOKS)
MAGIC = b'PWOOPER1'
DIRECTORY = struct.Struct(f'<8s{len(PARTS) + len(HOOKS)}I')
LEVELS = b''.join(struct.pack('<HB', move, level) for move, level in teaching.LEVEL_MOVES) + b'\0\0\xff'


@lru_cache(maxsize=1)
def _reference():
    source = (gen9_assets.SOURCE_ROOT / moon.SOURCE).read_bytes()
    if sha256(source).hexdigest() != moon.SOURCE_SHA:
        raise RomError('Paldean Wooper requires the pinned species reference')
    block = source.split(b'[SPECIES_WOOPER_PALDEA] =', 1)[1].split(b'[SPECIES_CLODSIRE] =', 1)[0]
    for value in (b'MON_TYPES(TYPE_POISON, TYPE_GROUND)', b'.weight = 110,',
                  b'ABILITY_POISON_POINT, ABILITY_WATER_ABSORB, ABILITY_UNAWARE',
                  b'EVO_LEVEL, 20, SPECIES_CLODSIRE'):
        if value not in block:
            raise RomError('Paldean Wooper pinned species rules differ')


def _stamp():
    # Only new encounters call this. Rebuild the stock checksum and initial moves.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x8C20, 0x2800 | SPECIES), ('b', 1, 'none'),
        ('h', 0x8D60, 0x2800), ('b', 1, 'none'), ('ldr', 0, TAG),
        ('h', 0x8560, 0x2100, 0x62E1, 0x6321, 0x6361, 0x0020, 0x3028, 0x7001),
        ('bl', 'checksum'), ('h', 0x0020), *_call(moon.INITIAL), ('bl', 'checksum'),
        ('h', 0x2001, 0xBD10), ('label', 'none'), ('h', 0x2000, 0xBD10),
        ('label', 'checksum'), ('h', 0x0020, 0x3020, 0x2118, 0x2200),
        ('label', 'sum'), ('h', 0x8803, 0x18D2, 0x3002, 0x3901), ('b', 1, 'sum'),
        ('h', 0x83A2, 0x4770), ('label', 'call'), ('h', 0x4718),
    ])


def _ability(previous):
    # The second and hidden ability slots already agree with Johto Wooper.
    return _assemble([
        ('h', 0x2C00 | SPECIES), ('b', 1, 'native'), ('h', 0x0601, 0x0E09, 0x2900),
        ('b', 1, 'native'), ('h', 0x8D6A), ('ldr', 3, TAG), ('h', 0x429A),
        ('b', 1, 'native'), ('h', 0x2000 | POISON_POINT), ('ldr', 3, oink.LAST_ABILITY),
        ('h', 0x8018), *_jump(GBA_BASE + shared.ABILITY + 12),
        ('label', 'native'), *_jump(previous),
    ])


def _entry(previous, active):
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 0, masks.ACTIVE), ('h', 0x7800, 0x2101), *_call(active),
        ('h', 0x2800), ('b', 0, 'native'), ('h', 0x3121, 0x2203, 0x700A, 0x2204, 0x704A),
        ('label', 'native'), ('h', 0x0020), *_call(previous), ('h', 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _evolution(previous, tag):
    # Keep the original level, held item, and evolution eligibility checks.
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(previous), ('h', 0x2800 | QUAGSIRE), ('b', 1, 'done'),
        ('h', 0x0020), *_call(tag), ('h', 0x2800), ('b', 0, 'johto'), ('ldr', 0, CLODSIRE),
        ('b', 14, 'done'), ('label', 'johto'), ('h', 0x2000 | QUAGSIRE),
        ('label', 'done'), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _clear(previous):
    # r8 points to the old species halfword. This ROM's setter leaves the checksum untouched.
    return _assemble([
        ('h', 0xB40F, 0x7821, 0x7862, 0x0212, 0x1851), ('ldr', 2, CLODSIRE), ('h', 0x4291),
        ('b', 1, 'native'), ('h', 0x4640, 0x8801, 0x2900 | SPECIES), ('b', 1, 'native'),
        ('h', 0x8941), ('ldr', 2, TAG), ('h', 0x4291), ('b', 1, 'native'), ('h', 0x2100, 0x8141),
        ('ldr', 1, CLODSIRE - SPECIES), ('h', 0x2218),
        ('label', 'sum'), ('h', 0x8803, 0x18C9, 0x3002, 0x3A01), ('b', 1, 'sum'),
        ('h', 0x4640, 0x3804, 0x8001),
        ('label', 'native'), ('h', 0xBC0F), *_jump(previous),
    ])


def _programs(address, prior):
    tag = address['tag']
    learn = address['learn'] + len(moon._learn(0, 0, species=SPECIES, marker=TAG))
    directory = DIRECTORY.pack(MAGIC, *(address[name] for name in PARTS), *(prior[name] for name in HOOKS))
    return {'tag': teaching.tag_code(), 'stamp': _stamp(), 'active': tauros.variant_code(tag, species=SPECIES),
            'ability': _ability(prior['ability']) + directory,
            'learn': moon._learn(prior['learn'], learn, species=SPECIES, marker=TAG) + LEVELS,
            'entry': _entry(prior['entry'], address['active']), 'evolve': _evolution(prior['evolve'], tag),
            'clear': _clear(prior['clear'])}


def routes(rom):
    raw = rom.read(shared.ABILITY, 8)
    if raw[:4] != EVOLUTION_BEFORE[:4]:
        return {}
    at = rom.pointer(shared.ABILITY + 4) - 1
    directory = at + len(_ability(0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        return {}
    _, *pointers = DIRECTORY.unpack(rom.read(directory, DIRECTORY.size))
    address = dict(zip(PARTS, pointers[:len(PARTS)], strict=True))
    prior = dict(zip(HOOKS, pointers[len(PARTS):], strict=True))
    for name, payload in _programs(address, prior).items():
        start = address[name] - GBA_BASE
        if (start < 0 or start % 4 or (start, start + len(payload)) not in rom.allocations
                or rom.read(start, len(payload)) != payload):
            raise RomError(f'Paldean Wooper owned {name} differs')
    if any(rom.read(site, 8) != hook(address[name] - GBA_BASE) for name, site in HOOKS.items()):
        raise RomError('Paldean Wooper native dispatch differs')
    return {name: value | 1 for name, value in address.items()} | {'prior': prior}


def effective_hook(rom, site, current):
    for name, at in HOOKS.items():
        if site == at:
            installed = routes(rom)
            if installed:
                return hook((installed['prior'][name] & ~1) - GBA_BASE)
            break
    return current


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[EVOLUTION:EVOLUTION + 8] != EVOLUTION_BEFORE:
        raise RomError('Paldean Wooper requires the verified native evolution target entry')
    if not rom._writable(EVOLUTION, EVOLUTION + 8):
        rom.authorize(EVOLUTION, EVOLUTION + 8, 'Choose the Paldean Wooper evolution target')


def _identities(rom):
    names = rom.pointer(0x144)
    abilities = rom.pointer(0x1D73A50)
    stats = rom.pointer(0x1BC)
    table = rom.pointer(0x6D140)
    if (rom.read(names + 11 * SPECIES, 11) != encode_text('乌波', 11)
            or rom.read(names + 11 * CLODSIRE, 11) != encode_text('土王', 11)
            or rom.read(abilities + 6 * SPECIES, 6) != struct.pack('<3H', 6, 11, 109)
            or rom.read(stats + 28 * SPECIES, 12) != bytes.fromhex('372d2d0f19190b04ff340100')
            or rom.read(table + 40 * SPECIES, 40) != struct.pack('<4H', 4, 20, QUAGSIRE, 0) + bytes(32)):
        raise RomError('Paldean Wooper original stats, ability, or evolution differs')


def validate(project):
    from . import native_mega_z_weights as weights, native_weight_modifiers as modifiers
    from .native_next103_mega_routes import previous_weight

    rom = project.rom
    try:
        installed = routes(rom)
        if installed:
            _identities(rom)
            if not moon.routes(rom) or not rare.routes(rom) or not tauros.routes(rom):
                raise RomError('Paldean Wooper must retain the prior native form owners')
            weight_at = previous_weight(rom, rom.pointer(modifiers.ENTRY + 4) - 1)
            owner = weights._owner(rom, weight_at, include_wooper=True)
            if owner is None or owner[2] != installed['active']:
                raise RomError('Paldean Wooper must retain its projected battle weight')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    from .native_mega_z_weights import add_wooper

    rom = project.rom
    authorize(rom)
    _reference()
    _identities(rom)
    teaching.check_moves(project)
    if routes(rom) or rom.read(EVOLUTION, 8) != EVOLUTION_BEFORE or not moon.routes(rom) or not rare.routes(rom):
        raise RomError('Paldean Wooper requires the verified previous form dispatch')
    tauros.routes(rom)
    prior = {name: GBA_BASE + rom.pointer(site + 4) for name, site in HOOKS.items()}
    if any(rom.read(site, 8) != hook((prior[name] & ~1) - GBA_BASE) for name, site in HOOKS.items()):
        raise RomError('Paldean Wooper requires the original descriptor hooks')
    sizes = {name: len(code) for name, code in _programs(dict.fromkeys(PARTS, GBA_BASE), prior).items()}
    with rom.transaction('Add the saved Paldean Wooper battle and evolution form'):
        at = {name: GBA_BASE + _allocate_best(rom, sizes[name], 0, len(rom.data))
              for name in sorted(sizes, key=sizes.get, reverse=True)}
        for name, program in _programs(at, prior).items():
            rom.write(at[name] - GBA_BASE, program)
        for name, site in HOOKS.items():
            rom.write(site, hook(at[name] - GBA_BASE))
        additional_weight = add_wooper(project, at['active'] | 1)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'addresses': routes(rom), 'runtime_bytes': sum(sizes.values()) + additional_weight}
