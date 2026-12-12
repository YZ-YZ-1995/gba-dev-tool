"""Preserve Roaming Gimmighoul in native Pokémon records and battle stats."""

from hashlib import sha256
import struct

from . import gimmighoul_evolution as evolution, native_oinkologne_form as oink
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_numbering import current_id
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _jump, hook


SPECIES, DEX = evolution.SPECIES, 999
STORAGE, TAG, RUN_AWAY = 0x2A, 0x47A1, 50
BASE_STATS = bytes((45, 30, 25, 80, 75, 45))
WEIGHT = 1
HABITAT, SLOT, TABLE = (24, 16), 6, 0x551534
FIELD, STOCK = TABLE+4*SLOT+2, 377
LEVELS = (23, 38)
SAVE_BLOCK_ONE, CALCULATE = 0x03005D8C, 0x08068D0D
MAGIC = b'GIMMFORM'
DIRECTORY = struct.Struct('<8s3I')


def tag_code():
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'chest'),
        ('h', 0x8D41), ('ldr', 2, TAG), ('h', 0x4291), ('b', 1, 'chest'), ('h', 0x2001, 0x4770),
        ('label', 'chest'), ('h', 0x2000, 0x4770),
    ])


def wild_code():
    # r0 is the newly constructed wild mon. Scripted Chest encounters and
    # the original wild Chest on a different map do not receive this tag.
    group, area = HABITAT
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'done'),
        ('h', 0x8D41, 0x2900), ('b', 1, 'done'), ('ldr', 1, SAVE_BLOCK_ONE), ('h', 0x6809, 0x2900),
        ('b', 0, 'done'), ('h', 0x8889), ('ldr', 2, group | (area << 8)), ('h', 0x4291), ('b', 1, 'done'),
        ('ldr', 1, TAG), ('h', 0x8541, 0x8B82, 0x1852, 0x8382), ('ldr', 3, CALCULATE), ('h', 0x4718),
        ('label', 'done'), ('h', 0x4770),
    ])


def _stats(fallback, row):
    # Use an alternate full stat row before the original stat calculator.
    # r8 is the saved record; r2 and other original temporaries stay live.
    return _assemble([
        ('h', 0xB401, 0x4640, 0x8C03), ('ldr', 0, SPECIES), ('h', 0x4283), ('b', 1, 'chest'),
        ('h', 0x4640, 0x8D40), ('ldr', 3, TAG), ('h', 0x4298), ('b', 1, 'chest'),
        ('h', 0xBC01), ('ldr', 3, row), ('ldr', 0, row-28*SPECIES),
        ('h', 0x9002, 0x9300, 0x4640), *_jump(GBA_BASE+oink.STATS+8),
        ('label', 'chest'), ('h', 0xBC01), *_jump(fallback),
    ])


def _row(rom):
    base = rom.pointer(0x1BC)+28*SPECIES
    old = rom.read(base, 28)
    if old[:6] != bytes((45, 30, 70, 10, 75, 70)):
        raise RomError('Chest Gimmighoul base statistics differ')
    return BASE_STATS+old[6:]


def _references():
    from .native_rare_evolution_forms import SOURCES
    from .native_tandemaus_evolution import SOURCE_SHA256

    raw = (SOURCES/'gen_9_families.h').read_bytes()
    if sha256(raw).hexdigest() != SOURCE_SHA256:
        raise RomError('Pinned Roaming Gimmighoul source differs')
    source = raw.decode('utf-8')
    rows = [source.split(f'[SPECIES_GIMMIGHOUL_{form}] =', 1)[1].split('[SPECIES_', 1)[0]
            for form in ('CHEST', 'ROAMING')]
    for row in rows:
        if any(required not in row for required in ('MON_TYPES(TYPE_GHOST)', 'sGimmighoulLevelUpLearnset',
                'sGimmighoulTeachableLearnset', 'IF_BAG_ITEM_COUNT, ITEM_GIMMIGHOUL_COIN, 999')):
            raise RomError('Gimmighoul forms no longer share the pinned move and evolution rules')
    if '.abilities = { ABILITY_RUN_AWAY, ABILITY_NONE, ABILITY_NONE }' not in rows[1] or '.weight = 1,' not in rows[1]:
        raise RomError('Pinned Roaming Gimmighoul ability or weight differs')


def recognize_wild(rom, address):
    size = len(tag_code())
    start = address-GBA_BASE
    code = tag_code()+wild_code()
    if (start % 4 or (start, start+len(code)) not in rom.allocations or rom.read(start, len(code)) != code
            or rom.read(rom.pointer(0x6D448)+2*(SPECIES-1), 2) != struct.pack('<H', DEX)):
        raise RomError('Roaming Gimmighoul wild form program or identity differs')
    return {'tag': address, 'wild': address+size}


def stats_hook(rom, fallback):
    from . import native_bloodmoon_ursaluna as moon, native_gourgeist_sizes as gourgeist

    native = hook(fallback-GBA_BASE)
    live = rom.read(oink.STATS, len(native))
    current = gourgeist.effective_stats_hook(rom, moon.effective_stats_hook(rom, live))
    if current == native:
        if current != live:
            raise RomError('Alternate statistic readers require the original Gimmighoul layer')
        return live
    start = struct.unpack_from('<I', current, 4)[0] - GBA_BASE - 1
    row = GBA_BASE+start+len(_stats(0, GBA_BASE))
    code = _stats(fallback, row)+_row(rom)
    if (start % 4 or (start, start+len(code)) not in rom.allocations or rom.read(start, len(code)) != code
            or current != hook(start)):
        raise RomError('Roaming Gimmighoul statistic owner differs')
    return live


def routes(rom):
    from . import native_squawkabilly_plumage as shared

    if rom.read(shared.WILD_RETURN, 8) == shared.BEFORE[shared.WILD_RETURN]:
        return {}
    _, at = shared._wild_owner(rom, shared._tauros(rom)[0])
    return at.get('roaming', {})


def _placement(project, current):
    from .native_dlc_end_encounters import _slot

    row = _slot(project, FIELD, SLOT, HABITAT, LEVELS, STOCK, current)
    if not any(index != SLOT and species == STOCK for index, species in enumerate(project.wild_encounters._species(row))):
        raise RomError('The Mt. Pyre slot would remove the original Dusclops')


def validate(project):
    from . import native_squawkabilly_plumage as shared, native_tauros_form as tauros

    rom = project.rom
    try:
        at = routes(rom)
        if not at:
            return []
        _placement(project, SPECIES)
        if evolution.validate(project):
            raise RomError('Roaming Gimmighoul requires the existing complete coin evolution')
        if not evolution.success_owner(rom)[1]:
            raise RomError('Native coin evolution must clear the Roaming Gimmighoul marker')
        previous = tauros.routes(rom)
        if (stats_hook(rom, previous['stats_route']) == hook(previous['stats_route']-GBA_BASE)
                or not shared.has_roaming_ability(rom)):
            raise RomError('Roaming Gimmighoul native stats or ability dispatch is absent')
    except (RomError, ValueError, IndexError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    from . import native_squawkabilly_plumage as shared, native_tauros_form as tauros

    rom = project.rom
    _references()
    _placement(project, STOCK)
    if routes(rom) or evolution.validate(project):
        raise RomError('Roaming Gimmighoul requires the existing verified coin evolution and default form')
    if (rom.read(rom.pointer(0x144)+11*SPECIES, 11) != encode_text('索财灵', 11)
            or rom.read(rom.pointer(0x1C0)+13*RUN_AWAY, 13) != encode_text('逃跑', 13)):
        raise RomError('Gimmighoul or Run Away identity differs')
    tauros_routes = tauros.routes(rom)
    if not tauros_routes or not shared.owner(rom):
        raise RomError('Roaming Gimmighoul requires the installed shared form selectors')
    wild, tauros_tag = tauros_routes['wild'], tauros_routes['tag']
    wild_start, current = shared._wild_owner(rom, wild)
    if 'tea' not in current:
        raise RomError('Roaming Gimmighoul requires the existing Tatsugiri and Artisan wild routes')
    ability_start, female, _ = shared._ability_owner(rom)
    success_start, _ = evolution.success_owner(rom)
    success = evolution.success_code(clear_roaming=True, coin=current_id(rom, evolution.COIN))
    before = tauros_routes['stats_route']
    programs = tag_code()+wild_code()
    stat_size = len(_stats(0, GBA_BASE))
    ability = shared._ability(female, tauros_tag, roaming=True)
    ability += shared.ABI.pack(shared.ROAMING_ABILITY, female, wild, tauros_tag)
    with rom.transaction('Add repeatable Roaming Gimmighoul on Mt. Pyre'):
        allocations = dict(rom.allocations)
        for start in (wild_start, ability_start, success_start):
            rom.release(start, allocations[start])
        positions = {}
        for key, size in sorted((('ability', len(ability)), ('tag', len(programs)), ('stats', stat_size+28), ('success', len(success))),
                                key=lambda specification: -specification[1]):
            positions[key] = _allocate_best(rom, size, 0, len(rom.data))
        tag = GBA_BASE+positions['tag']
        row = GBA_BASE+positions['stats']+stat_size
        wild_dispatch = shared._stamp(wild, current['wild'], current['tea'], tag+len(tag_code()))
        wild_dispatch += DIRECTORY.pack(MAGIC, current['tag'], current['tea'], tag)
        wild_pos = _allocate_best(rom, len(wild_dispatch), 0, len(rom.data))
        rom.write(positions['tag'], programs)
        rom.write(positions['stats'], _stats(before, row)+_row(rom))
        rom.write(positions['ability'], ability)
        rom.write(positions['success'], success)
        rom.write(wild_pos, wild_dispatch)
        rom.write(oink.STATS, hook(positions['stats']))
        rom.write(shared.WILD_RETURN, hook(wild_pos))
        rom.write(shared.ABILITY, hook(positions['ability']))
        rom.write(evolution.SUCCESS, hook(positions['success']))
        rom.write(FIELD, struct.pack('<H', SPECIES))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'addresses': routes(rom), 'habitat': HABITAT, 'levels': LEVELS, 'wild_slot': SLOT}
