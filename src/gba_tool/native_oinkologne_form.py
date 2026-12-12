"""Resolve female Oinkologne through the existing saved personality field."""

from hashlib import sha256
import struct

from . import gen9_assets
from .dragonize import _allocate_best
from .resources import decode_indexed_png, encode_4bpp_tiles
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


SPECIES, GENDER_RATIO = 1210, 127
MALE_STATS = bytes((110, 100, 75, 65, 59, 80))
FEMALE_STATS = bytes((115, 90, 70, 65, 59, 90))
AROMA_VEIL, LAST_ABILITY = 165, 0x0203F008
STATS, ABILITY, LOAD = 0x1F03AE8, 0x6B6F4, 0x76E04
STAT_CALCULATOR = (0x1F03AB8, 0x1F03CF2)
LEARNSET, INITIAL, EVOLVE, LEVEL_UP, REMINDER = (0x1D6A6FC, 0x1D6A718, 0x1D6A77C,
                                                       0x1D6A810, 0x1D6A8EC)
LEARNSET_TABLE = GBA_BASE + 0x1D6A708
BEFORE = {
    STATS: bytes.fromhex('9b00634400934046'),
    ABILITY: bytes.fromhex('011c0906090e201c'),
    LOAD: bytes.fromhex('0134052cefdd30bc01bc0047'),
    LEARNSET: bytes.fromhex('028c024b9200d058'),
    INITIAL: bytes.fromhex('0700328c134b9200d358'),
    EVOLVE: bytes.fromhex('f8b5028c1f4b9200d158'),
    LEVEL_UP: bytes.fromhex('f7b5028c284b9200d458'),
    REMINDER: bytes.fromhex('224b9200d3583821'),
}
MOVES = (33, 39, 574, 497, 341, 343, 91, 29, 281, 36, 526, 253, 38, 414, 562)
FEMALE_LEVELS = (1, 1, 3, 6, 9, 12, 15, 17, 23, 28, 30, 34, 39, 45, 51)
MALE_LEVELS = (1, 1, 5, 8, 12, 15, 17, 23, 27, 26, 34, 38, 42, 48, 54)
SOURCES = {
    'src/data/pokemon/species_info/gen_9_families.h': '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1',
    'src/data/pokemon/level_up_learnsets/gen_9.h': 'c589a8fbc87fe6f1dc641321d2559926f82e218666bdcb3293c1e49c040af23a',
}
FILES = (
    ('front_sprite', 'front.png', 'cba09b26d4522d2ef25e1d4d5b0981e0eb3f642a8a70b7be4179ded70edf57a5'),
    ('back_sprite', 'back.png', '109a373af1391a3e5fb5fd7e6c4cdadcab7ed1fd8d9800b6094899a18be9d4b4'),
    ('normal_palette', 'normal.pal', '65581dc8c9260961c0bff6fae57fc502d3a4710d9cbded36fdc74e7dddd25e1b'),
    ('shiny_palette', 'shiny.pal', 'd839feafb5dbbba77db6f9b771dbe49d79553346de60f31d755223d98af1f5c7'),
    ('icon', 'icon.png', '16d61b70e207c970fe670e293d5eddc4df3505a737e59f6343622aeee0543158'),
)


def assets():
    root, _, provenance = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    out = {}
    for role, filename, digest in FILES:
        relative = f'graphics/pokemon/oinkologne/f/{filename}'
        data = gen9_assets._read_source(root, relative, digest, provenance)
        if filename.endswith('.pal'):
            out[role] = gen9_assets._palette(data).ljust(32, b'\0')
            continue
        pixels, _ = decode_indexed_png(data)
        width = 32 if role == 'icon' else 64
        allowed_height = (64, 128) if role == 'front_sprite' else (64,)
        if len(pixels) not in allowed_height or any(len(row) != width for row in pixels):
            raise RomError(f'Female Oinkologne {role} geometry differs')
        if role == 'front_sprite' and pixels[:64] != pixels[-64:]:
            raise RomError('Female Oinkologne front has distinct second animation frame')
        out[role] = encode_4bpp_tiles(pixels[:64])
    return out


def _selector(fallback, rows):
    # r0 Pokemon*, r1 rendered species. Each row preselects both palette slots.
    return _assemble([
        ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'fallback'),
        ('h', 0x7802, 0x2A00 | GENDER_RATIO), ('b', 2, 'fallback'),
        ('h', 0x6802, 0x6843, 0x405A, 0x0C13, 0x405A, 0x0412, 0x0C12, 0x2A07),
        ('ldr', 0, rows), ('b', 8, 'selected'), ('h', 0x3010),
        ('label', 'selected'), ('h', 0x4770),
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
    ])


def _stats(at):
    # r2 holds the actual species. Replace both native base-stat views.
    return _assemble([
        ('ldr', 0, SPECIES), ('h', 0x4282), ('b', 1, 'native'),
        ('h', 0x4640, 0x7800, 0x2800 | GENDER_RATIO), ('b', 2, 'native'),
        ('ldr', 3, at), ('ldr', 0, at - 28 * SPECIES), ('h', 0x9002), ('b', 14, 'continue'),
        ('label', 'native'), ('h', 0x1AA3, 0x009B, 0x4463),
        ('label', 'continue'), ('h', 0x9300, 0x4640), *_jump(GBA_BASE + STATS + 8),
    ])


def _ability():
    # r4 names the species and r5 holds the party record. Only slot zero differs.
    return _assemble([
        ('h', 0x0601, 0x0E09, 0x2900), ('b', 1, 'native'),
        ('ldr', 2, SPECIES), ('h', 0x4294), ('b', 1, 'native'),
        ('h', 0x782A, 0x2A00 | GENDER_RATIO), ('b', 2, 'native'),
        ('h', 0x2000 | AROMA_VEIL), ('ldr', 3, LAST_ABILITY), ('h', 0x8018),
        *_jump(GBA_BASE + ABILITY + 12),
        ('label', 'native'), ('h', 0x0020), *_jump(GBA_BASE + ABILITY + 8),
    ])


def _learnset(at):
    return _assemble([
        ('h', 0x8C02), ('ldr', 3, SPECIES), ('h', 0x429A), ('b', 1, 'native'),
        ('h', 0x7803, 0x2B00 | GENDER_RATIO), ('b', 2, 'native'),
        ('ldr', 0, at), ('h', 0x4770),
        ('label', 'native'), ('ldr', 3, LEARNSET_TABLE), ('h', 0x681B, 0x0092, 0x58D0, 0x4770),
    ])


def _load():
    # Stock has just copied slot r4 to party r5. Heal no HP and write no Flash.
    return _assemble([
        ('h', 0x2064, 0x4360, 0x1940, 0x7802, 0x2A00 | GENDER_RATIO), ('b', 2, 'next'),
        ('h', 0x8C02), ('ldr', 3, SPECIES), ('h', 0x429A), ('b', 1, 'next'),
        ('h', 0x7CC2, 0x2304, 0x421A), ('b', 1, 'next'),
        ('h', 0xB401, 0x2141, 0x2200), *_call(0x0806A518),
        ('ldr', 1, SPECIES), ('h', 0x4288, 0xBC01), ('b', 1, 'next'),
        *_call(0x08068D0C),
        ('label', 'next'), ('h', 0x3401, 0x2C05), ('b', 13, 'loop'),
        ('h', 0xBC30, 0xBC01, 0x4700),
        ('label', 'loop'), *_jump(0x08076DEA), ('label', 'call'), ('h', 0x4718),
    ])


def _learnset_rows():
    def encode(levels):
        by_level = sorted(zip(MOVES, levels), key=lambda pair: pair[1])
        return b''.join(struct.pack('<HB', move, level) for move, level in by_level) + b'\0\0\xff'
    return encode(MALE_LEVELS), encode(FEMALE_LEVELS)


def _learnset_hooks():
    bodies = {
        INITIAL: [('h', 0x0007, 0x0030), *_call(GBA_BASE + LEARNSET), ('h', 0x0003)],
        EVOLVE: [('h', 0xB5F8, 0x0004), *_call(GBA_BASE + LEARNSET), ('h', 0x0001, 0x0020)],
        LEVEL_UP: [('h', 0xB5F7, 0xB403), *_call(GBA_BASE + LEARNSET), ('h', 0x0004, 0xBC03)],
        REMINDER: [('h', 0x0007), *_call(GBA_BASE + LEARNSET), ('h', 0x0003, 0x0038, 0x2138)],
    }
    return {site: _assemble([*body, *_jump(GBA_BASE + site + len(BEFORE[site])),
                            ('label', 'call'), ('h', 0x4718)]) for site, body in bodies.items()}


def _installed_hook(site, at):
    prefix = struct.pack('<HHI', 0x4A00, 0x4710, GBA_BASE + at + 1) if site == EVOLVE else hook(at)
    return prefix + b'\xc0\x46' * ((len(BEFORE[site]) - 8) // 2)


def _species_row(rom, installed):
    row = rom.pointer(0x1BC) + 28 * SPECIES
    abilities = rom.pointer(0x1D73A50) + 6 * SPECIES
    table = rom.pointer(LEARNSET_TABLE - GBA_BASE)
    male_moves, _ = _learnset_rows()
    level = rom.pointer(table + 4 * SPECIES)
    if (rom.read(row, 6) != MALE_STATS
            or rom.read(row + 16, 1) != bytes((GENDER_RATIO if installed else 0,))
            or rom.read(abilities, 6) != bytes.fromhex('5701c1002f00')
            or rom.read(abilities - 6, 2) != bytes((AROMA_VEIL, 0))
            or rom.read(level, len(male_moves)) != male_moves):
        raise RomError('Oinkologne native species, ability or learnset identity differs')
    return row


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items())
            or any(sha256((gen9_assets.SOURCE_ROOT / name).read_bytes()).hexdigest() != digest
                   for name, digest in SOURCES.items())):
        raise RomError('Female Oinkologne requires the verified native species readers')
    for site, raw in BEFORE.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Female Oinkologne native form')


def _owner(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return {}
    from . import native_squawkabilly_plumage as shared_ability
    from .native_tauros_form import saved_hook

    shared = shared_ability._ability_owner(rom)
    if (shared and not shared[1]
            and all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items() if site != ABILITY)):
        return {}
    _species_row(rom, True)
    native = {site: saved_hook(rom, site) if site in (STATS, LEARNSET)
              else rom.read(site, len(raw)) for site, raw in BEFORE.items()}
    owners = {site: struct.unpack_from('<I', raw, 4)[0]-GBA_BASE-1 for site, raw in native.items()}
    if shared and shared[1]:
        owners[ABILITY] = shared[1] - GBA_BASE
    program_size = len(_stats(GBA_BASE))
    move_size = len(_learnset(GBA_BASE))
    payloads = {STATS: _stats(GBA_BASE + owners[STATS] + program_size) + FEMALE_STATS,
                ABILITY: _ability(), LOAD: _load(), LEARNSET: _learnset(GBA_BASE + owners[LEARNSET] + move_size)
                + _learnset_rows()[1], **_learnset_hooks()}
    for site, code in payloads.items():
        position = owners[site]
        if (position & 3 or (position, position + len(code)) not in rom.allocations
                or rom.read(position, len(code)) != code
                or (native[site] != _installed_hook(site, position)
                    and (site != ABILITY or not shared or not shared[1]))):
            raise RomError('Female Oinkologne has a differing native form owner')
    return owners


def install(project):
    rom = project.rom
    authorize(rom)
    if _owner(rom):
        raise RomError('Female Oinkologne form is already installed')
    row = _species_row(rom, False)
    stats_size = len(_stats(GBA_BASE))
    moves_size = len(_learnset(GBA_BASE))
    moves = _learnset_rows()[1]
    programs = {ABILITY: _ability(), LOAD: _load(), **_learnset_hooks()}
    with rom.transaction('Add female Oinkologne gender, statistics, ability and level-up moves'):
        stat = _allocate_best(rom, stats_size + len(FEMALE_STATS), 0, len(rom.data))
        learn = _allocate_best(rom, moves_size + len(moves), 0, len(rom.data))
        programs.update({STATS: _stats(GBA_BASE + stat + stats_size) + FEMALE_STATS,
                         LEARNSET: _learnset(GBA_BASE + learn + moves_size) + moves})
        positions = {STATS: stat, LEARNSET: learn}
        for site, code in programs.items():
            at = positions.get(site)
            if at is None:
                at = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(at, code)
            rom.write(site, _installed_hook(site, at))
        rom.write(row + 16, bytes((GENDER_RATIO,)))
        _owner(rom)
    return {'stat': stat, 'learnset': learn, 'extra_rom_bytes': sum(map(len, programs.values()))}


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError) as error:
        return [{'severity': 'error', 'message': str(error)}]


def stat_calculator_view(rom):
    start, end = STAT_CALCULATOR
    current = rom.read(start, end - start)
    if current != rom.source[start:end] and _owner(rom):
        offset = STATS - start
        old = BEFORE[STATS]
        current = current[:offset] + old + current[offset + len(old):]
    return current
