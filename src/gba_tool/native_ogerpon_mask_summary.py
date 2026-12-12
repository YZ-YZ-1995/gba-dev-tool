"""Use the selected Pokémon's form artwork in the native summary."""

import struct

from . import native_ogerpon_mask_art as art, native_ogerpon_masks as masks
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook
from .validation import rom_proof


PORTRAIT, PALETTE, ADVANCE = 0x1C4620, 0x1C4750, 0x1C4768
BEFORE = {
    PORTRAIT: bytes.fromhex('0c480d4940180178'),
    PALETTE: bytes.fromhex('6888a96cea68aaf639f8041c6ff616ffa0880121a5f680fc'),
}
DEPENDENCIES = (
    (0x1C45F4, PORTRAIT), (PORTRAIT + 8, 0x1C4660),
    (ADVANCE, 0x1C4778), (0x6E7CC, 0x6E7F0), (0x6E7F4, 0x6E800),
    (0x3458C, 0x345B4), (0x6A068, 0x6A084),
    (0x1B8F38, 0x1B8F6C),
)
SUMMARY, MON_GFX = 0x0203CF1C, 0x020244D4
SCREEN = 0x030022C0
GET_GFX_BUFFER, GET_PALETTE = 0x0806F4F9, 0x0806E7CD
LOAD_COMPRESSED_PALETTE, SET_PALETTE_TAG = 0x0803458D, 0x0806A069
SUMMARY_SLOT = 0x40BE
PARTY_SLOT_FROM_MENU = 0x081B8F39


def _active_record(lookup, bench):
    from .native_mega_feraligatr import PLAYER
    from .native_terapagos_art import BATTLE_FLAG

    # Both renderers pass the copied Pokémon at summary context + 0x0C.
    return _assemble([
        ('ldr', 2, BATTLE_FLAG), ('h', 0x7812, 0x0792), ('b', 5, 'select'),
        ('h', 0x0002, 0x3A0C, 0x6813), ('ldr', 2, PLAYER), ('h', 0x4293), ('b', 1, 'select'),
        ('h', 0x380C), ('ldr', 2, SUMMARY_SLOT), ('h', 0x5C82, 0x2A06), ('b', 2, 'copy'),
        # The menu rearranges the records, while the battle flags keep their original slot order.
        ('h', 0xB570, 0x000D, 0x0006, 0x360C, 0x2064, 0x4350, 0x18C4, 0x0010),
        *_call(PARTY_SLOT_FROM_MENU), ('h', 0x2806), ('b', 2, 'ordinary'),
        ('h', 0x0002, 0x0020, 0x0029), *_call(bench), ('h', 0x2800), ('b', 1, 'done'),
        ('label', 'ordinary'), ('h', 0x0030, 0x0029), *_call(lookup),
        ('label', 'done'), ('h', 0xBD70),
        ('label', 'copy'), ('h', 0x300C),
        ('label', 'select'), ('ldr', 3, lookup | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _battle_form(table, stellar, terastal, tera_party, hero_rows):
    from .battle_party_tail import BATTLE_POINTER
    from .native_cud_chew import TERA_STORAGE_START
    from .native_mega_feraligatr import GET_DATA, INDEXES, MEGA
    from .native_tera_shift import SPECIES
    from .native_terastal import COUNT, POSITIONS, STELLAR
    from . import native_zero_to_hero as hero

    return _assemble([
        # Saved battle flags are indexed by party slot and survive switching out.
        ('h', 0xB5F0, 0x0004, 0x000D, 0x0016), ('ldr', 3, SPECIES), ('h', 0x429D),
        ('b', 1, 'palafin'), ('ldr', 0, BATTLE_POINTER), ('h', 0x6800, 0x2800), ('b', 0, 'none'),
        ('ldr', 1, TERA_STORAGE_START), ('h', 0x1840, 0x7801, 0x1C72, 0x4291), ('b', 1, 'terastal'),
        ('h', 0x7841, 0x2900 | (STELLAR + 1)), ('b', 1, 'terastal'), ('ldr', 0, stellar), ('b', 14, 'shininess'),
        # The ordinary Terastal artwork requires a matching on-field player battler.
        ('label', 'terastal'), ('h', 0x2700),
        ('label', 'battler'), ('ldr', 1, COUNT), ('h', 0x7809, 0x428F), ('b', 2, 'none'),
        ('ldr', 1, POSITIONS), ('h', 0x5DC9, 0x07C9), ('b', 4, 'next_battler'),
        ('h', 0x0078), ('ldr', 1, INDEXES), ('h', 0x5A08, 0x42B0), ('b', 1, 'next_battler'),
        ('h', 0x0038), *_call(tera_party), ('h', 0x2800), ('b', 0, 'none'),
        ('ldr', 0, terastal), ('b', 14, 'shininess'),
        ('label', 'next_battler'), ('h', 0x3701, 0x2F04), ('b', 3, 'battler'), ('b', 14, 'none'),
        ('label', 'palafin'), ('ldr', 3, hero.SPECIES), ('h', 0x429D), ('b', 1, 'mega'),
        ('ldr', 0, BATTLE_POINTER), ('h', 0x6800, 0x2800), ('b', 0, 'none'),
        ('ldr', 1, hero.STATE), ('h', 0x5A40, 0x40F0, 0x07C0), ('b', 5, 'none'),
        ('ldr', 0, hero_rows), ('b', 14, 'shininess'),
        ('label', 'mega'), ('ldr', 0, MEGA), ('h', 0x6800, 0x2800), ('b', 0, 'none'),
        ('h', 0x7840, 0x0880, 0x40F0, 0x07C0), ('b', 5, 'none'),
        ('ldr', 6, table),
        ('label', 'row'), ('h', 0x8830, 0x2800), ('b', 0, 'none'), ('h', 0x42A8), ('b', 1, 'next'),
        ('h', 0x8870, 0x2800), ('b', 0, 'found'),
        ('h', 0x0020, 0x210C, 0x2200), *_call(GET_DATA), ('h', 0x8871, 0x4288), ('b', 0, 'found'),
        ('label', 'next'), ('h', 0x3608), ('b', 14, 'row'),
        ('label', 'found'), ('h', 0x6870),
        ('label', 'shininess'),
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'done'), ('h', 0x3000 | art.ROW.size), ('label', 'done'), ('h', 0xBDF0),
        ('label', 'none'), ('h', 0x2000, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _battle_program(rom, sources, at):
    from . import native_mega_profile_art as mega, native_mega_baxcalibur_art as baxcalibur
    from . import native_mega_raichu_art as raichu, native_mega_tatsugiri_art as tatsugiri
    from .item_numbering import current_id
    from .native_mega_battle_art import selector_code
    from .native_tera_shift import SPECIES as TERAPAGOS

    lookup, _, _, owned = sources
    rows = []
    for species, config in mega.PROFILES.items():
        picture = owned.get(f"mega_{config['name']}_rows")
        if picture:
            rows.append((species, 0, picture))
            if 'alias' in config:
                rows.append((config['alias'], 0, picture))
    rows.append((baxcalibur.SPECIES, 0, owned['mega_baxcalibur_rows']))
    for index, stone in enumerate(raichu.PROFILES):
        rows.append((raichu.SPECIES, current_id(rom, stone), owned[raichu.KEY] + index * 2 * art.ROW.size))
    selector = owned['mega_tatsugiri_selector'] - GBA_BASE
    end = dict(rom.allocations)[selector]
    directory = tatsugiri.DIRECTORY.unpack(rom.read(end - tatsugiri.DIRECTORY.size, tatsugiri.DIRECTORY.size))
    if directory[0] != tatsugiri.CANONICAL_MAGIC:
        raise RomError('Battle summary requires the installed canonical Mega Tatsugiri artwork')
    rows.append((tatsugiri.poses.SPECIES, 0, owned['mega_tatsugiri_rows']))
    tera_party = owned['terapagos_selector'] + len(selector_code(TERAPAGOS, 0, 0, 0))
    form_args = (owned['terapagos_stellar_rows'], owned['terapagos_rows'], tera_party, owned['palafin_hero_rows'])
    bench = at + len(_active_record(lookup, 1))
    table = bench + len(_battle_form(0, *form_args))
    return (_active_record(lookup, bench) + _battle_form(table, *form_args)
            + b''.join(struct.pack('<HHI', *row) for row in sorted(rows)) + bytes(8))


def _portrait(lookup, decompress, *, palette_only=False):
    # r2 owns the summary context and r5 names the rendered species.
    picture = [('h', 0x6801, 0x2900), ('b', 0, 'native')] if palette_only else []
    return _assemble([
        ('h', 0xB404, 0x0010, 0x300C, 0x8869), *_call(lookup), ('h', 0xBC04, 0x2800),
        ('b', 0, 'native'), *picture, ('h', 0xB401), ('ldr', 1, MON_GFX), ('h', 0x6809, 0x2900),
        ('b', 0, 'temporary'), ('h', 0x6889), ('b', 14, 'load'),
        ('label', 'temporary'), ('h', 0x2000, 0x2101), *_call(GET_GFX_BUFFER), ('h', 0x0001),
        ('label', 'load'), ('h', 0xBC01, 0x6800, 0x2201), *_call(decompress),
        *_jump(GBA_BASE + ADVANCE),
        ('label', 'native'), ('ldr', 0, SCREEN), ('ldr', 1, 0x439), ('h', 0x1840, 0x7801),
        *_jump(GBA_BASE + PORTRAIT + len(BEFORE[PORTRAIT])),
        ('label', 'call'), ('h', 0x4718),
    ])


def _palette(lookup):
    return _assemble([
        ('h', 0x8868, 0x6CA9, 0x68EA), *_call(GET_PALETTE), ('h', 0x0004),
        ('ldr', 0, SUMMARY), ('h', 0x6800, 0x300C, 0x8869), *_call(lookup),
        ('h', 0x2800), ('b', 0, 'native'), ('ldr', 1, GBA_BASE + 0x130), ('h', 0x6809),
        ('ldr', 2, 8 * masks.SPECIES), ('h', 0x1889, 0x428C), ('b', 1, 'shiny'),
        ('h', 0x6881), ('b', 14, 'color'), ('label', 'shiny'), ('h', 0x68C1),
        # Keep the normal summary's active tag while supplying the mask colors.
        ('label', 'color'), ('h', 0x88A2, 0xB406, 0x4668), *_call(LOAD_COMPRESSED_PALETTE),
        ('h', 0xB002), ('b', 14, 'tag'),
        ('label', 'native'), ('h', 0x0020), *_call(LOAD_COMPRESSED_PALETTE),
        ('label', 'tag'), ('h', 0x88A0, 0x2101), *_call(SET_PALETTE_TAG),
        *_jump(GBA_BASE + ADVANCE), ('label', 'call'), ('h', 0x4718),
    ])


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items())
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES)
            or rom.read(0x6E7F0, 4) != rom.read(0x130, 4)
            or rom.read(0x6E800, 4) != rom.read(0x134, 4)):
        raise RomError('Ogerpon mask summary requires the verified native screen loader')


def _sources(rom, shared_forms):
    from .native_oinkologne_visuals import summary_lookup

    _native(rom)
    address = art._owner(rom)
    lookup = summary_lookup(rom, address['lookup'])
    variants = shared_forms and (address.get('squawk_rows') or address.get('tauros_rows')
                                 or address.get('tatsugiri_rows'))
    if variants:
        lookup = address['selection']
    return lookup, address['decompress'], bool(variants and address.get('squawk_rows')), address


def _programs(rom, *, shared_forms=True, active=None, sources=None):
    sources = sources or _sources(rom, shared_forms)
    lookup, decompress, palette_only, _ = sources
    if active is None and rom.read(PORTRAIT, len(BEFORE[PORTRAIT])) != BEFORE[PORTRAIT]:
        prototype = _portrait(lookup, decompress, palette_only=palette_only)
        literal = prototype.index(struct.pack('<I', lookup | 1))
        at = rom.pointer(PORTRAIT + 4) - 1
        installed = int.from_bytes(rom.read(at + literal, 4), 'little')
        if installed != lookup | 1:
            start = installed - GBA_BASE - 1
            program = _battle_program(rom, sources, installed - 1)
            if ((start, start + len(program)) not in rom.allocations
                    or rom.read(start, len(program)) != program):
                raise RomError('Battle summary record selector differs')
            active = installed
    lookup = active or lookup
    return {PORTRAIT: _portrait(lookup, decompress, palette_only=palette_only),
            PALETTE: _palette(lookup)}


def _hook(site, location):
    return hook(location) + b'\xC0\x46' * ((len(BEFORE[site]) - 8) // 2)


@rom_proof
def _owner(rom, programs=None):
    for site, code in (programs or _programs(rom)).items():
        at = rom.pointer(site + 4) - 1
        if (at & 3 or (at, at + len(code)) not in rom.allocations
                or rom.read(at, len(code)) != code
                or rom.read(site, len(BEFORE[site])) != _hook(site, at)):
            raise RomError('Ogerpon mask summary code ownership differs')


def authorize(rom):
    _native(rom)
    for site, raw in BEFORE.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Native Ogerpon held-mask summary art')


def validate(project):
    rom = project.rom
    try:
        if any(rom.read(site, len(raw)) != raw for site, raw in BEFORE.items()):
            _owner(rom)
        return []
    except (RomError, ValueError, IndexError) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(site, len(raw)) != raw for site, raw in BEFORE.items()):
        raise RomError('Ogerpon mask summary requires untouched native screen hooks')
    programs = _programs(rom)
    with rom.transaction('Show ordinary Ogerpon masks in the native Pokémon summary'):
        for site, code in sorted(programs.items(), key=lambda row: len(row[1]), reverse=True):
            at = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(at, code)
            rom.write(site, _hook(site, at))
        _owner(rom)
    return {'bytes': sum(map(len, programs.values())), 'added_art_bytes': 0, 'extra_ram': 0}


def upgrade_forms(project, *, previous=None):
    rom = project.rom
    if previous is None:
        previous = _programs(rom, shared_forms=False, active=0)
    desired = _programs(rom, active=0)
    with rom.transaction('Show saved Squawkabilly and Paldean Tauros variants in the summary'):
        for site, payload in desired.items():
            at = rom.pointer(site + 4) - 1
            old = previous[site]
            if (at, at + len(old)) not in rom.allocations or rom.read(at, len(old)) != old:
                raise RomError('Expanded summary requires its unmodified original form selector')
            if len(old) == len(payload):
                rom.write(at, payload)
            else:
                target = _allocate_best(rom, len(payload), 0, len(rom.data))
                rom.write(target, payload)
                rom.write(site, _hook(site, target))
                if struct.pack('<I', GBA_BASE + at + 1) not in rom.data:
                    rom.release(at, at + len(old))
        _owner(rom)


def install_battle_forms(project):
    rom = project.rom
    sources = _sources(rom, True)
    previous = _programs(rom, sources=sources)
    _owner(rom, previous)
    if previous != _programs(rom, active=0, sources=sources):
        raise RomError('Battle summary record selector is already installed')
    with rom.transaction('Draw battle summary pictures from the selected live party slot'):
        prototype = _battle_program(rom, sources, GBA_BASE)
        at = _allocate_best(rom, len(prototype), 0, len(rom.data))
        program = _battle_program(rom, sources, GBA_BASE + at)
        rom.write(at, program)
        for site, code in _programs(rom, active=GBA_BASE + at, sources=sources).items():
            rom.write(rom.pointer(site + 4) - 1, code)
        _owner(rom, _programs(rom, sources=sources))
    return {'bytes': len(program), 'extra_ram': 0}
