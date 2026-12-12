"""Show held-mask and Mega types and abilities in the original summary."""

import struct

from . import native_ogerpon_mask_art as art, native_ogerpon_masks as masks
from . import native_paldean_wooper_summary as wooper
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, hook
from .validation import rom_proof


TYPE = wooper.ENTRY
ABILITY_NAME, ABILITY_DESCRIPTION = 0x1C2FE8, 0x1C303C
ABILITY_SITES = (ABILITY_NAME, ABILITY_DESCRIPTION)
BEFORE = {
    ABILITY_NAME: bytes.fromhex('0978a8f653fb041c'),
    ABILITY_DESCRIPTION: bytes.fromhex('0978a8f629fb041c'),
}
ABILITY_GETTER = 0x0806B694
DESCRIPTION_ENTRY = 10
MEGA_PROFILE_ENTRY = 2 * DESCRIPTION_ENTRY
GRASS = 12
TYPE_PAIRS = bytes(value for _, secondary, _ in masks.MASKS.values() for value in (GRASS, secondary))
MAGIC = b'OGERSUM1'
MEGA_MAGIC = b'MEGASUM1'
MEGA_SHARED_MAGIC = b'MEGASUM2'
MEGA_TYPE_MAGIC = b'MEGATYP1'
TERA_MAGIC = b'TERASUM1'
PARTY_MAGIC = b'PARTYSUM'


def _type_program(at, old, art_lookup, art_rows):
    def program(row_base):
        return _assemble([
            # r5 is the summary's cached species. The copied party record starts 0x64 earlier.
            ('h', 0x0028, 0x3864, 0x8829), *_call(art_lookup), ('h', 0x2800),
            ('b', 0, 'ordinary'),
            ('ldr', 3, art_rows), ('h', 0x1AC0, 0x08C0), ('ldr', 4, row_base),
            ('h', 0x1824, 0x8829, 0x00C8, 0x1A40),
            ('ldr', 3, GBA_BASE + TYPE + 9), ('h', 0x4718),
            ('label', 'ordinary'), ('ldr', 3, GBA_BASE + old + 1), ('h', 0x4718),
            ('label', 'call'), ('h', 0x4718),
        ])

    row = GBA_BASE + at + len(program(0))
    base = row - wooper.STAT_ROW_BYTES * masks.SPECIES - 6
    return program(base) + TYPE_PAIRS + MAGIC + struct.pack('<I', old)


def _mega_ability(z_match, finder):
    from . import native_champions_mega as z, native_mega_feraligatr as mega

    # The native summary stores the input list pointer at +0 and its selected party index at +0x40BE.
    # Only the player's already evolved battle slots can override the ordinary ability.
    return [
        ('ldr', 2, z.BATTLE), ('h', 0x6812, 0x2A00), ('b', 0, 'regular'),
        ('h', 0x000A, 0x3A78, 0x6813), ('ldr', 1, mega.PLAYER), ('h', 0x428B), ('b', 1, 'regular'),
        ('ldr', 3, 0x40BE), ('h', 0x5CD3, 0x2B06), ('b', 2, 'regular'),
        ('ldr', 1, mega.MEGA), ('h', 0x6809, 0x2900), ('b', 0, 'regular'),
        ('h', 0x7849, 0x40D9, 0x2304, 0x4219), ('b', 0, 'regular'),
        ('h', 0x8DD1, 0xB402), *_call(z_match), ('h', 0xBC02, 0x2800), ('b', 1, 'mega'),
        ('h', 0x9800), *_call(finder), ('h', 0x2800), ('b', 0, 'regular'),
        ('label', 'mega'), ('h', 0x8880, 0xB002, 0xBD00),
        ('label', 'regular'), ('h', 0x9800, 0x9901),
    ]


def _mega_profiles(z_match, finder, party_slot=0):
    from . import native_champions_mega as z, native_mega_feraligatr as mega

    # r0 is the displayed species, r1 the summary context. Return the active profile
    # and its type pair, whose offset differs between Z and same-species Mega rows.
    slot = [
        ('h', 0xB501),
        ('ldr', 2, z.BATTLE), ('h', 0x6812, 0x2A00), ('b', 0, 'no_profile'),
        ('h', 0x680B), ('ldr', 2, mega.PLAYER), ('h', 0x4293), ('b', 1, 'no_profile'),
        ('ldr', 3, 0x40BE), ('h', 0x5CCB, 0x2B06), ('b', 2, 'no_profile'),
    ]
    restore, discard = [], 0xB001
    if party_slot:
        slot = [('h', 0xB503, 0x0008), *_call(party_slot),
                ('h', 0x2806), ('b', 2, 'no_profile'), ('h', 0x0003)]
        restore, discard = [('h', 0x9800, 0x9901)], 0xB002
    return [
        ('label', 'profile'), *slot,
        ('ldr', 2, mega.MEGA), ('h', 0x6812, 0x2A00), ('b', 0, 'no_profile'),
        ('h', 0x7852, 0x40DA, 0x2304, 0x421A), ('b', 0, 'no_profile'),
        *restore, ('h', 0x8DC9, 0xB402), *_call(z_match), ('h', 0xBC02, 0x2800), ('b', 0, 'same_species'),
        ('h', 0x2100 | (z.PROFILE.size - 2)), ('b', 14, 'type_pair'),
        ('label', 'same_species'), ('h', 0x9800), *_call(finder), ('h', 0x2800), ('b', 0, 'profile_done'),
        ('h', 0x2100 | (mega.PROFILE.size - 2)),
        ('label', 'type_pair'), ('h', 0x1841), ('b', 14, 'profile_done'),
        ('label', 'no_profile'), ('h', 0x2000),
        ('label', 'profile_done'), ('h', discard, 0xBD00),
    ]


def _mega_type_program(profile, old):
    return _assemble([
        ('h', 0x8828, 0x0029, 0x3970), *_call(profile), ('h', 0x2800), ('b', 0, 'ordinary'),
        # Supply a virtual species row to both existing native type icon loads.
        ('h', 0x000C, 0x3C06, 0x8829, 0x00C8, 0x1A40, 0x0081, 0x1A64),
        ('ldr', 3, GBA_BASE + TYPE + 9), ('h', 0x4718),
        ('label', 'ordinary'), ('ldr', 3, GBA_BASE + old + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ]) + MEGA_TYPE_MAGIC + struct.pack('<I', old)


def _tera_ability():
    from . import native_tera_shift as shift, native_terastal as tera
    from .native_mega_feraligatr import PLAYER
    from .native_terastal_species import TERAFORM_ZERO

    # The summary is a snapshot, so resolve the corresponding live player slot.
    return _assemble([
        ('h', 0xB570), ('ldr', 2, shift.SPECIES), ('h', 0x4290), ('b', 1, 'none'),
        ('ldr', 2, tera.BATTLE_POINTER), ('h', 0x6812, 0x2A00), ('b', 0, 'none'),
        ('h', 0x3978, 0x680B), ('ldr', 2, PLAYER), ('h', 0x4293), ('b', 1, 'none'),
        ('ldr', 2, 0x40BE), ('h', 0x5C8C, 0x2C05), ('b', 8, 'none'),
        ('ldr', 2, tera.COUNT), ('h', 0x7816, 0x2E04), ('b', 8, 'none'), ('h', 0x2500),
        ('label', 'slot'), ('h', 0x42B5), ('b', 2, 'none'), ('h', 0x0069),
        ('ldr', 2, tera.INDEXES), ('h', 0x5A53, 0x42A3), ('b', 1, 'next'),
        ('ldr', 2, tera.MONS), ('h', 0x2358, 0x436B, 0x5AD0),
        ('ldr', 2, shift.SPECIES), ('h', 0x4290), ('b', 1, 'next'),
        ('ldr', 2, shift.ABILITIES), ('h', 0x5A50),
        ('ldr', 2, shift.SHELL), ('h', 0x4290), ('b', 0, 'found'),
        ('ldr', 2, TERAFORM_ZERO), ('h', 0x4290), ('b', 0, 'found'),
        ('label', 'next'), ('h', 0x3502), ('b', 14, 'slot'),
        ('label', 'none'), ('h', 0x2000), ('label', 'found'), ('h', 0xBD70),
    ])


def _battle_party_slot():
    from .native_mega_feraligatr import PLAYER
    from .native_ogerpon_mask_summary import PARTY_SLOT_FROM_MENU, SUMMARY_SLOT
    from .native_terapagos_art import BATTLE_FLAG
    from .battle_party_tail import BATTLE_POINTER

    # The battle menu lists active Pokémon first while form state uses party order.
    return _assemble([
        ('ldr', 2, BATTLE_FLAG), ('h', 0x7812, 0x0792), ('b', 5, 'none'),
        ('ldr', 2, BATTLE_POINTER), ('h', 0x6812, 0x2A00), ('b', 0, 'none'),
        ('h', 0x6801), ('ldr', 2, PLAYER), ('h', 0x4291), ('b', 1, 'none'),
        ('ldr', 2, SUMMARY_SLOT), ('h', 0x5C80, 0x2806), ('b', 2, 'none'),
        ('ldr', 3, PARTY_SLOT_FROM_MENU), ('h', 0x4718),
        ('label', 'none'), ('h', 0x2006, 0x4770),
    ])


def _party_tera_ability(party_slot):
    from . import native_tera_shift as shift, native_terastal_species as tera
    from .native_cud_chew import TERA_STORAGE_START

    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 2, shift.SPECIES), ('h', 0x4290), ('b', 0, 'find'),
        ('ldr', 2, masks.SPECIES), ('h', 0x4290), ('b', 1, 'none'),
        ('label', 'find'), ('h', 0x0008, 0x3878), *_call(party_slot),
        ('h', 0x2805), ('b', 8, 'none'),
        ('ldr', 1, shift.BATTLE_POINTER), ('h', 0x6809), ('ldr', 2, TERA_STORAGE_START),
        ('h', 0x188A, 0x7813, 0x3001, 0x4283), ('b', 1, 'shell'),
        ('ldr', 3, masks.SPECIES), ('h', 0x429C), ('b', 0, 'ogerpon'),
        ('h', 0x7853, 0x2B00 | tera.STELLAR), ('b', 1, 'shell'),
        ('ldr', 0, tera.TERAFORM_ZERO), ('h', 0xBD10),
        ('label', 'ogerpon'), ('ldr', 0, tera.EMBODY_ASPECT), ('h', 0xBD10),
        ('label', 'shell'), ('ldr', 3, shift.SPECIES), ('h', 0x429C), ('b', 1, 'none'),
        ('h', 0x3801), ('ldr', 2, shift.PARTY_SHIFTED), ('h', 0x5C8B, 0x40C3, 0x07DB),
        ('b', 5, 'none'), ('ldr', 0, shift.SHELL), ('h', 0xBD10),
        ('label', 'none'), ('h', 0x2000, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _ability_program(art_lookup, art_rows, battle_profile, mega_sources=(), *, shared=False,
                     tera=0, party_slot=0):
    entries = []
    for site in ABILITY_SITES:
        entries.extend((('bl', 'resolve'), ('h', 0x1C04),
                        ('ldr', 3, GBA_BASE + site + 9), ('h', 0x4718)))
    profiles = []
    boost = []
    if shared:
        profiles = _mega_profiles(*mega_sources, party_slot)
        boost = [('h', 0x3978), ('bl', 'profile'), ('h', 0x2800), ('b', 0, 'regular'),
                 ('h', 0x8880, 0xB002, 0xBD00), ('label', 'regular'), ('h', 0x9800, 0x9901)]
    elif mega_sources:
        boost = _mega_ability(*mega_sources)
    crystal = [*_call(tera), ('h', 0x2800), ('b', 0, 'before_mega'), ('h', 0xB002, 0xBD00),
               ('label', 'before_mega'), ('h', 0x9800, 0x9901)] if tera else []
    code = _assemble([
        *entries, *profiles, ('label', 'resolve'),
        # The summary supplied a species and the address of its ability slot.
        ('h', 0xB503), *crystal, *boost,
        ('h', 0x0002, 0x0008, 0x386C, 0x0011), *_call(art_lookup),
        ('h', 0x2800), ('b', 0, 'ordinary'),
        ('ldr', 3, art_rows), ('h', 0x1AC0, 0x08C0), ('ldr', 1, battle_profile + 1),
        ('h', 0x5C08, 0xB002, 0xBD00),
        ('label', 'ordinary'), ('h', 0xBC03, 0x7809), *_call(ABILITY_GETTER), ('h', 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])
    if shared:
        return (code + MEGA_SHARED_MAGIC + (PARTY_MAGIC + struct.pack('<I', party_slot) if party_slot else b'')
                + (TERA_MAGIC + struct.pack('<I', tera) if tera else b''))
    return code + MEGA_MAGIC if mega_sources else code


def _sources(rom):
    # Reuse the ordinary mask resolver even when future forms have separate art selectors.
    art_data = art._owner(rom)
    battle, _ = masks._owner(rom)
    profile = battle['lookup'] + len(masks.lookup_code(0))
    if rom.read(profile - GBA_BASE, len(masks.PROFILE)) != masks.PROFILE:
        raise RomError('Ogerpon summary requires the reviewed ordinary mask profiles')
    return art_data['lookup'], art_data['data'], profile


def _mega_sources(rom):
    from . import native_champions_mega as champions, native_mega_feraligatr as mega

    z, _ = champions._owner(rom)
    return z['match'], mega._owner(rom)['find']


def _active(rom):
    return any(rom.read(site, len(before)) != before for site, before in BEFORE.items())


def _type_location(rom):
    at = rom.pointer(TYPE + 4) - 1
    if rom.read(TYPE, 8) != hook(at):
        raise RomError('Summary type entry differs')
    end = at + len(_mega_type_program(0, 0))
    marker = end - len(MEGA_TYPE_MAGIC) - 4
    if rom.read(marker, len(MEGA_TYPE_MAGIC)) != MEGA_TYPE_MAGIC:
        return at, None
    previous, = struct.unpack('<I', rom.read(marker + len(MEGA_TYPE_MAGIC), 4))
    if ((at, end) not in rom.allocations or not 0 < previous < len(rom.data)
            or previous % 4 or previous == at):
        raise RomError('Mega summary type fallback differs')
    return previous, at


def previous_type_hook(rom):
    """Expose the chained Paldean Wooper hook to its original owner."""
    if not _active(rom):
        return rom.read(TYPE, 8)
    start, _ = _type_location(rom)
    marker = start + len(_type_program(0, 0, 0, 0)) - len(MAGIC) - 4
    if (rom.read(marker, len(MAGIC)) != MAGIC
            or (start, marker + len(MAGIC) + 4) not in rom.allocations):
        raise RomError('Ogerpon summary type hook lacks its verified fallback')
    old, = struct.unpack('<I', rom.read(marker + len(MAGIC), 4))
    if not 0 < old < len(rom.data) or old % 4 or old == start:
        raise RomError('Ogerpon summary Paldean Wooper fallback differs')
    return hook(old)


@rom_proof
def _owner(rom):
    lookup, rows, profile = _sources(rom)
    old, = struct.unpack_from('<I', previous_type_hook(rom), 4)
    type_at, wrapper = _type_location(rom)
    ability_at = rom.pointer(ABILITY_NAME + 4) - 1
    ability = _ability_program(lookup, rows, profile)
    tera = 0
    party_slot = 0
    if wrapper is not None:
        end = dict(rom.allocations).get(ability_at, ability_at)
        if end - ability_at >= 12 and rom.read(end - 12, 8) == TERA_MAGIC:
            tera, = struct.unpack('<I', rom.read(end - 4, 4))
            if not tera:
                raise RomError('Missing Terastal summary callback')
            if end - ability_at >= 24 and rom.read(end - 24, 8) == PARTY_MAGIC:
                party_slot, = struct.unpack('<I', rom.read(end - 16, 4))
                if not party_slot:
                    raise RomError('Missing battle party summary index callback')
        ability = _ability_program(lookup, rows, profile, _mega_sources(rom), shared=True,
                                   tera=tera, party_slot=party_slot)
    elif (ability_at, ability_at + len(ability)) not in rom.allocations:
        ability = _ability_program(lookup, rows, profile, _mega_sources(rom))
    expected = (
        (type_at, _type_program(type_at, old - GBA_BASE - 1, lookup, rows)),
        (ability_at, ability),
    )
    if party_slot:
        from .native_ogerpon_mask_summary import _native
        from .native_tera_shift import owner as shift_owner

        _native(rom)
        if not shift_owner(rom).get('party_shifted'):
            raise RomError('Battle party ability summary requires tracked Tera Shift party slots')
        expected += ((party_slot - GBA_BASE, _battle_party_slot()),
                     (tera - GBA_BASE, _party_tera_ability(party_slot)))
    elif tera:
        expected += ((tera - GBA_BASE, _tera_ability()),)
    if wrapper is not None:
        profile_entry = GBA_BASE + ability_at + MEGA_PROFILE_ENTRY
        expected += ((wrapper, _mega_type_program(profile_entry, type_at)),)
    if (any(at % 4 or (at, at + len(code)) not in rom.allocations
            or rom.read(at, len(code)) != code for at, code in expected)
            or rom.read(ABILITY_NAME, 8) != hook(ability_at)
            or rom.read(ABILITY_DESCRIPTION, 8) != hook(ability_at + DESCRIPTION_ENTRY)):
        raise RomError('Ogerpon summary profile code differs')
    wooper._owner(rom)
    return type_at, ability_at


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + len(raw)] != raw
                                           for site, raw in BEFORE.items()):
        raise RomError('Ogerpon summary requires the verified original ability renderers')
    for site, size in ((TYPE, 8), *((site, len(raw)) for site, raw in BEFORE.items())):
        if not rom._writable(site, site + size):
            rom.authorize(site, site + size, 'Native Ogerpon hold-mask summary')


def validate(project):
    rom = project.rom
    try:
        if _active(rom):
            _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Ogerpon summary profile: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if _active(rom):
        raise RomError('Ogerpon summary profile is already installed')
    wooper._owner(rom)
    old = rom.pointer(TYPE + 4) - 1
    lookup, rows, profile = _sources(rom)
    type_size = len(_type_program(0, old, lookup, rows))
    ability = _ability_program(lookup, rows, profile)
    with rom.transaction('Show Ogerpon held mask typing and ability in the Pokémon summary'):
        ability_at = _allocate_best(rom, len(ability), 0, len(rom.data))
        type_at = _allocate_best(rom, type_size, 0, len(rom.data))
        rom.write(ability_at, ability)
        rom.write(type_at, _type_program(type_at, old, lookup, rows))
        rom.write(TYPE, hook(type_at))
        rom.write(ABILITY_NAME, hook(ability_at))
        rom.write(ABILITY_DESCRIPTION, hook(ability_at + DESCRIPTION_ENTRY))
        _owner(rom)
    return {'type_program': type_at, 'ability_program': ability_at,
            'paldean_wooper_fallback': old, 'bytes': type_size + len(ability)}


def install_mega_abilities(project):
    rom = project.rom
    _, previous_at = _owner(rom)
    sources = _sources(rom)
    previous = _ability_program(*sources)
    ability = _ability_program(*sources, _mega_sources(rom))
    if ((previous_at, previous_at + len(previous)) not in rom.allocations
            or rom.read(previous_at, len(previous)) != previous
            or any(rom.data.count(struct.pack('<I', GBA_BASE + previous_at + delta + 1)) != 1
                   for delta in (0, DESCRIPTION_ENTRY))):
        raise RomError('Mega summary upgrade requires the original two owned ability entries')
    with rom.transaction('Show each active Mega form ability in the battle party summary'):
        rom.release(previous_at, previous_at + len(previous))
        at = _allocate_best(rom, len(ability), 0, len(rom.source))
        rom.write(at, ability)
        rom.write(ABILITY_NAME, hook(at))
        rom.write(ABILITY_DESCRIPTION, hook(at + DESCRIPTION_ENTRY))
        _owner(rom)
    return {'ability_program': at, 'allocated_bytes': len(ability), 'released_bytes': len(previous)}


def install_mega_types(project):
    rom = project.rom
    type_at, previous_at = _owner(rom)
    sources, mega = _sources(rom), _mega_sources(rom)
    previous = _ability_program(*sources, mega)
    ability = _ability_program(*sources, mega, shared=True)
    if ((previous_at, previous_at + len(previous)) not in rom.allocations
            or rom.read(previous_at, len(previous)) != previous
            or any(rom.data.count(struct.pack('<I', GBA_BASE + previous_at + delta + 1)) != 1
                   for delta in (0, DESCRIPTION_ENTRY))):
        raise RomError('Mega type summary requires the original Mega ability entries')
    with rom.transaction('Show the selected Mega profile types in the battle party summary'):
        rom.release(previous_at, previous_at + len(previous))
        at = _allocate_best(rom, len(ability), 0, len(rom.source))
        rom.write(at, ability)
        rom.write(ABILITY_NAME, hook(at))
        rom.write(ABILITY_DESCRIPTION, hook(at + DESCRIPTION_ENTRY))
        types = _mega_type_program(GBA_BASE + at + MEGA_PROFILE_ENTRY, type_at)
        type_wrapper = _allocate_best(rom, len(types), 0, len(rom.source))
        rom.write(type_wrapper, types)
        rom.write(TYPE, hook(type_wrapper))
        _owner(rom)
    return {'ability_program': at, 'type_program': type_wrapper, 'allocated_bytes': len(ability) + len(types),
            'released_bytes': len(previous)}


def install_terapagos_ability(project):
    rom = project.rom
    type_at, previous_at = _owner(rom)
    _, wrapper = _type_location(rom)
    sources, mega = _sources(rom), _mega_sources(rom)
    previous = _ability_program(*sources, mega, shared=True)
    if wrapper is None or (previous_at, previous_at + len(previous)) not in rom.allocations:
        raise RomError('Terastal summary requires the original shared Mega profile')
    with rom.transaction('Show active Terapagos abilities in the battle summary'):
        callback = _tera_ability()
        lookup = _allocate_best(rom, len(callback), 0, len(rom.data))
        ability = _ability_program(*sources, mega, shared=True, tera=GBA_BASE + lookup)
        at = _allocate_best(rom, len(ability), 0, len(rom.data))
        rom.write(lookup, callback)
        rom.write(at, ability)
        rom.write(ABILITY_NAME, hook(at))
        rom.write(ABILITY_DESCRIPTION, hook(at + DESCRIPTION_ENTRY))
        rom.write(wrapper, _mega_type_program(GBA_BASE + at + MEGA_PROFILE_ENTRY, type_at))
        _owner(rom)
    return {'ability_program': at, 'lookup': GBA_BASE + lookup, 'bytes': len(ability) + len(callback)}


def install_battle_party_abilities(project):
    from .icon_space_compaction import _references
    from .native_tera_shift import track_party_forms

    rom = project.rom
    type_at, previous = _owner(rom)
    _, wrapper = _type_location(rom)
    end = dict(rom.allocations)[previous]
    sources, mega = _sources(rom), _mega_sources(rom)
    trailer = rom.read(end - 12, 12)
    old_callback = int.from_bytes(trailer[8:], 'little')
    if (wrapper is None or trailer[:8] != TERA_MAGIC or not old_callback
            or rom.read(previous, end - previous)
            != _ability_program(*sources, mega, shared=True, tera=old_callback)):
        raise RomError('Battle party abilities require the original Terastal summary')
    with rom.transaction('Resolve battle party form abilities by original party order'):
        tracking = track_party_forms(rom)
        slot = _battle_party_slot()
        slot_at = GBA_BASE + _allocate_best(rom, len(slot), 0, len(rom.data))
        callback = _party_tera_ability(slot_at)
        tera = GBA_BASE + _allocate_best(rom, len(callback), 0, len(rom.data))
        ability = _ability_program(*sources, mega, shared=True, tera=tera, party_slot=slot_at)
        at = _allocate_best(rom, len(ability), 0, len(rom.data))
        rom.write(slot_at - GBA_BASE, slot)
        rom.write(tera - GBA_BASE, callback)
        rom.write(at, ability)
        rom.write(ABILITY_NAME, hook(at))
        rom.write(ABILITY_DESCRIPTION, hook(at + DESCRIPTION_ENTRY))
        rom.write(wrapper, _mega_type_program(GBA_BASE + at + MEGA_PROFILE_ENTRY, type_at))
        _owner(rom)
        old_tera = old_callback - GBA_BASE
        for start, stop in ((previous, end), (old_tera, old_tera + len(_tera_ability()))):
            if not tuple(_references(rom.data, [(start, stop)])):
                rom.release(start, stop)
    return {'ability_program': at, 'party_slot': slot_at, 'tera_callback': tera, 'tera_shift': tracking,
            'allocated_bytes': len(slot) + len(callback) + len(ability) + tracking['allocated_bytes']}
