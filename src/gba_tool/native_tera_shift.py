"""Apply Terapagos's own battle-entry form using the native stat calculator."""

import struct

from . import native_mega_feraligatr as forms
from .adapters import decode_text, encode_text
from .battle_party_tail import BATTLE_POINTER, SUPERSWEET
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .rocky_payload import _bl, _bl_target
from .wind_abilities import _assemble, _call, _jump


SPECIES, SHIFT, SHELL = 1318, 377, 378
BASE_STATS = bytes((90, 65, 85, 60, 65, 85, 0, 0))
TERASTAL_STATS = bytes((95, 95, 110, 85, 105, 110, 0, 0))
MONS, ABILITIES = forms.MONS, forms.ABILITIES
ALIVE, GET_RECORD, CALCULATE = 0x09D5B0A5, 0x09D66BE9, 0x08068D0D
ENTRY = 0x1D45FAC
BEFORE = bytes.fromhex('0400182b01d902f0cbfa1800')
HANDOFFS = {0x1D614D0: 0x0806B491, 0x1D614D4: 0x0806B415}
STOCK_RECALCULATE = 0x1D49754
EXPERIENCE_CALCULATORS = (0x59266, 0x594D0, 0x1BB34A, 0x1BB5B4)
BATTLER_COUNT = 0x0202406C
DESCRIPTION = '太乐巴戈斯登场时变为太晶形态，并获得太晶甲壳。'
MAGIC = b'TERASHF1'
PARTS = ('entry', 'apply', 'stats', 'party', 'pc', 'description')
DIRECTORY = struct.Struct(f'<{len(PARTS)}I')
FORM_BIT = 0x1000  # One bit per battler, above Supersweet Syrup's twelve party bits.
STELLAR_LEVEL = struct.Struct('<4sI')
STELLAR_LEVEL_MAGIC = b'TSLV'
# The two 16-byte Terastal side records end here in the zeroed battle allocation.
PARTY_SHIFTED = 0x17C


def _apply(projected, stats):
    # r0 is the real active battler. The stock post-battle calculator restores
    # ordinary player stats using the same retained species and current damage.
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x2803), ('b', 8, 'done'),
        ('h', 0x2558, 0x4365), ('ldr', 0, MONS), ('h', 0x182D, 0x8828),
        ('ldr', 6, SPECIES), ('h', 0x42B0), ('b', 1, 'done'),
        ('ldr', 7, ABILITIES), ('h', 0x0061, 0x187F, 0x8838),
        ('ldr', 1, SHIFT), ('h', 0x4288), ('b', 1, 'done'),
        ('h', 0x0020), *_call(ALIVE), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x0020), *_call(GET_RECORD), ('h', 0x0004, 0x210B, 0x2200),
        *_call(forms.GET_DATA), ('h', 0x42B0), ('b', 1, 'done'),
        ('h', 0x0020), ('ldr', 1, stats), ('h', 0x0032), *_call(projected),
        ('h', 0x3456, 0x8820, 0x8528, 0x8860, 0x85A8,
              0x88A0, 0x8068, 0x88E0, 0x80A8, 0x8920, 0x80E8,
              0x8960, 0x8128, 0x89A0, 0x8168),
        ('ldr', 0, SHELL), ('h', 0x8038),
        ('label', 'done'), ('h', 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _form_state():
    # r0 battler, r1 0 clear, 1 set, 2 read. Keep the low twelve party bits.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'none'), ('ldr', 2, BATTLE_POINTER),
        ('h', 0x6812, 0x2A00), ('b', 0, 'none'), ('ldr', 3, SUPERSWEET),
        ('h', 0x18D2), ('ldr', 3, FORM_BIT), ('h', 0x4083, 0x8810, 0x2902),
        ('b', 0, 'read'), ('h', 0x2900), ('b', 0, 'clear'), ('h', 0x4318), ('b', 14, 'write'),
        ('label', 'clear'), ('h', 0x4398), ('label', 'write'), ('h', 0x8010, 0x4770),
        ('label', 'read'), ('h', 0x4018, 0x4770), ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def _tracked_apply(original, state, *, party=False):
    # Only the completed native ability transition establishes the form.
    remember = []
    if party:
        from .native_terastal import POSITIONS

        remember = [
            ('ldr', 1, POSITIONS), ('h', 0x5D08, 0x07C0), ('b', 4, 'done'),
            ('h', 0x0060), ('ldr', 1, forms.INDEXES), ('h', 0x5A08, 0x2805), ('b', 8, 'done'),
            ('ldr', 1, BATTLE_POINTER), ('h', 0x6809, 0x2900), ('b', 0, 'done'),
            ('ldr', 2, PARTY_SHIFTED), ('h', 0x1889, 0x2201, 0x4082, 0x7808, 0x4310, 0x7008),
        ]
    code = _assemble([
        ('h', 0xB570, 0x2803), ('b', 8, 'done'), ('h', 0x0004, 0x0041),
        ('ldr', 5, ABILITIES), ('h', 0x186D, 0x882E), *_call(original),
        ('ldr', 0, SHIFT), ('h', 0x4286), ('b', 1, 'done'), ('h', 0x8828),
        ('ldr', 1, SHELL), ('h', 0x4288), ('b', 1, 'done'),
        ('h', 0x0020, 0x2101), *_call(state), *remember, ('label', 'done'), ('h', 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])
    return code + struct.pack('<II', original, state)


def verify_form_state(rom, state):
    at = state - GBA_BASE
    code = _form_state()
    if at < 0 or at & 3 or (at, at + len(code)) not in rom.allocations or rom.read(at, len(code)) != code:
        raise RomError('Tera Shift form state runtime differs')


def _tracked_apply_owner(rom, at, old_code):
    party = (at, at + len(_tracked_apply(0, 0, party=True))) in rom.allocations
    size = len(_tracked_apply(0, 0, party=party))
    old, state = struct.unpack('<II', rom.read(at + size - 8, 8))
    original = old - GBA_BASE
    if (at < 0 or at & 3 or (at, at + size) not in rom.allocations
            or rom.read(at, size) != _tracked_apply(old, state, party=party)
            or original < 0 or original & 3 or (original, original + len(old_code)) not in rom.allocations
            or rom.read(original, len(old_code)) != old_code):
        raise RomError('Tera Shift tracked entry runtime differs')
    verify_form_state(rom, state)
    if party:
        from .native_cud_chew import TERA_STORAGE_SIZE, TERA_STORAGE_START, storage_size

        if PARTY_SHIFTED != TERA_STORAGE_START + 32 or storage_size(rom) != TERA_STORAGE_SIZE:
            raise RomError('Tera Shift party marker requires the verified battle allocation')
    return state, party


def _entry(apply):
    # Switch-in effects use case 24 at both the initial send-out and later
    # replacements. Other ability events and explicit overrides stay native.
    return _assemble([
        ('h', 0x2B18), ('b', 1, 'native'), ('h', 0x2E00), ('b', 1, 'native'),
        ('h', 0xB40F, 0x0038), *_call(apply), ('h', 0xBC0F),
        ('label', 'native'), ('h', 0x0004, 0x2B18), ('b', 9, 'dispatch'),
        *_jump(0x09D4854D),
        ('label', 'dispatch'), ('h', 0x0018), *_jump(0x09D45FB9),
        ('label', 'call'), ('h', 0x4718),
    ])


def _give(normal):
    # A caught enemy is copied while the battle is still active. Recalculate
    # its ordinary stats before either native party or storage handoff.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x210B, 0x2200), *_call(forms.GET_DATA),
        ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'give'),
        ('h', 0x0020), *_call(CALCULATE),
        ('label', 'give'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E),
        ('ldr', 3, normal), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def _level(projected, stats, stellar=0):
    # These call sites have just stored the new EXP, but still have the old
    # level and max HP. Apply the normal stat calculator once for this form.
    eligible, select_stats = [], []
    if stellar:
        from .native_terastal_species import TERAFORM_ZERO

        eligible = [('b', 0, 'active'), ('ldr', 1, TERAFORM_ZERO), ('h', 0x4288)]
        select_stats = [
            ('h', 0x006B, 0x5AF3), ('ldr', 2, TERAFORM_ZERO), ('h', 0x4293),
            ('b', 1, 'calculate'), ('ldr', 1, stellar), ('label', 'calculate'),
        ]
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x210B, 0x2200), *_call(forms.GET_DATA),
        ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'ordinary'),
        ('ldr', 0, BATTLER_COUNT), ('h', 0x7807, 0x2F04), ('b', 8, 'ordinary'),
        ('h', 0x2500), ('ldr', 6, ABILITIES),
        ('label', 'scan'), ('h', 0x42BD), ('b', 2, 'ordinary'),
        ('h', 0x0068, 0x5A30), ('ldr', 1, SHELL), ('h', 0x4288),
        *eligible, ('b', 1, 'next'), ('label', 'active'),
        ('h', 0x0028), *_call(GET_RECORD), ('h', 0x42A0), ('b', 0, 'form'),
        ('label', 'next'), ('h', 0x3501), ('b', 14, 'scan'),
        ('label', 'form'), ('h', 0x0020), ('ldr', 1, stats), *select_stats, ('ldr', 2, SPECIES),
        *_call(projected), ('h', 0xBDF0),
        ('label', 'ordinary'), ('h', 0x0020, 0xBCF0, 0xBC08, 0x469E),
        ('ldr', 3, CALCULATE), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ]) + (STELLAR_LEVEL.pack(STELLAR_LEVEL_MAGIC, stellar) if stellar else b'')


def _experience_bl(site, address=CALCULATE):
    return _bl(GBA_BASE + site, address & ~1)


def _level_veneer(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)


def _uses_native_experience(rom):
    return all(rom.read(site, 4) == _experience_bl(site) for site in EXPERIENCE_CALCULATORS)


def _level_owner(rom, projected, stats):
    if _uses_native_experience(rom):
        return None
    first = EXPERIENCE_CALCULATORS[0]
    address = _bl_target(GBA_BASE + first, rom.read(first, 4))
    near = address - GBA_BASE
    at = rom.pointer(near + 4) - 1
    code = _level(projected, stats)
    end = dict(rom.allocations).get(at, at)
    if end - at == len(_level(projected, stats, GBA_BASE)):
        from .native_terastal_species import STELLAR_STATS

        marker, stellar = STELLAR_LEVEL.unpack(rom.read(end - STELLAR_LEVEL.size, STELLAR_LEVEL.size))
        offset = stellar - GBA_BASE
        if (marker != STELLAR_LEVEL_MAGIC or offset < 0 or offset & 3
                or (offset, offset + len(STELLAR_STATS)) not in rom.allocations
                or rom.read(offset, len(STELLAR_STATS)) != STELLAR_STATS):
            raise RomError('Tera Shift Stellar EXP stats differ')
        code = _level(projected, stats, stellar)
    if (near < 0 or near & 3 or (near, near + 8) not in rom.allocations
            or rom.read(near, 8) != _level_veneer(at)
            or at < 0 or at & 3 or (at, at + len(code)) not in rom.allocations
            or rom.read(at, len(code)) != code
            or any(rom.read(site - 12, 12) != rom.source[site - 12:site]
                   or rom.read(site, 4) != _experience_bl(site, address)
                   or rom.read(site + 4, 8) != rom.source[site + 4:site + 12]
                   for site in EXPERIENCE_CALCULATORS)):
        raise RomError('Tera Shift EXP calculator dispatch or exact owned runtime differs')
    return at


def _hook(at):
    return struct.pack('<HHIHH', 0x4A00, 0x4710, at + 1, 0x46C0, 0x46C0)


def _description(rom):
    return rom.pointer(0x1C4) + SHIFT * 4


def _programs(at, projected):
    return {
        'entry': _entry(at['apply']) + MAGIC + DIRECTORY.pack(*(at[name] for name in PARTS)),
        'apply': _apply(projected, at['stats']),
        'stats': TERASTAL_STATS,
        'party': _give(HANDOFFS[0x1D614D0]),
        'pc': _give(HANDOFFS[0x1D614D4]),
        'description': encode_text(DESCRIPTION),
    }


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[ENTRY:ENTRY + len(BEFORE)] != BEFORE:
        raise RomError('Tera Shift requires the verified switch-in ability dispatcher')
    if not rom._writable(ENTRY, ENTRY + len(BEFORE)):
        rom.authorize(ENTRY, ENTRY + len(BEFORE), 'Terapagos native entry form')
    for site, target in HANDOFFS.items():
        if rom.source[site:site + 4] != struct.pack('<I', target):
            raise RomError('Tera Shift requires the original capture handoff')
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Restore the caught Terapagos form')
    for site in EXPERIENCE_CALCULATORS:
        if rom.source[site:site + 4] != _experience_bl(site):
            raise RomError('Tera Shift requires the original EXP calculator calls')
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Retain Terapagos battle stats after leveling')


def _dependencies(rom):
    if (rom.read(STOCK_RECALCULATE, 4) != struct.pack('<I', CALCULATE)
            or rom.read(0x1D495C6, 8) != rom.source[0x1D495C6:0x1D495CE]
            or rom.read(0x1D66BE8, 28) != rom.source[0x1D66BE8:0x1D66C04]
            or rom.read(rom.pointer(0x1BC) + SPECIES * 28, 8) != BASE_STATS):
        raise RomError('Tera Shift native party calculator or ordinary species differs')
    names = rom.pointer(0x1C0)
    if (decode_text(rom.read(names + SHIFT * 13, 13)).strip() != '太晶变形'
            or decode_text(rom.read(names + SHELL * 13, 13)).strip() != '太晶甲壳'):
        raise RomError('Tera Shift ability identities differ')
    return forms._owner(rom)['projected']


def owner(rom):
    from .ability_summary_text import matches_text
    projected = _dependencies(rom)
    entry = rom.pointer(ENTRY + 4) - 1
    directory = entry + len(_entry(0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Tera Shift runtime directory differs')
    values = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    at = dict(zip(PARTS, values, strict=True))
    if at['entry'] != GBA_BASE + entry or rom.read(ENTRY, len(BEFORE)) != _hook(at['entry']):
        raise RomError('Tera Shift entry differs')
    for part, payload in _programs(at, projected).items():
        offset = at[part] - GBA_BASE
        if (offset & 3 or (offset, offset + len(payload)) not in rom.allocations
                or (not matches_text(rom, offset, payload) if part == 'description'
                    else rom.read(offset, len(payload)) != payload)):
            if part != 'apply':
                raise RomError(f'Tera Shift {part} differs')
            at['form_state'], party = _tracked_apply_owner(rom, offset, payload)
            if party:
                at['party_shifted'] = True
    if (rom.pointer(0x1D614D0) + GBA_BASE != at['party'] + 1
            or rom.pointer(0x1D614D4) + GBA_BASE != at['pc'] + 1
            or rom.pointer(_description(rom)) + GBA_BASE != at['description']):
        raise RomError('Tera Shift capture handoff or description differs')
    _level_owner(rom, projected, at['stats'])
    return at


def track_forms(rom):
    at = owner(rom)
    if 'form_state' in at:
        raise RomError('Tera Shift form state is already installed')
    original = at['apply']
    state = _form_state()
    state_at = _allocate_best(rom, len(state), 0, len(rom.data))
    rom.write(state_at, state)
    at['form_state'] = GBA_BASE + state_at
    application = _tracked_apply(original, at['form_state'])
    apply_at = _allocate_best(rom, len(application), 0, len(rom.data))
    rom.write(apply_at, application)
    at['apply'] = GBA_BASE + apply_at
    entry = _programs(at, 0)['entry']
    rom.write(at['entry'] - GBA_BASE, entry)
    return {'marker': at['form_state'], 'apply': apply_at, 'bytes': len(state) + len(application)}


def track_party_forms(rom):
    from .native_terastal import routes

    at = owner(rom)
    if 'form_state' not in at or 'party_shifted' in at or not routes(rom):
        raise RomError('Bench summary requires the original tracked Tera Shift and Terastal slots')
    previous = at['apply'] - GBA_BASE
    old_size = len(_tracked_apply(0, 0))
    original, = struct.unpack('<I', rom.read(previous + old_size - 8, 4))
    application = _tracked_apply(original, at['form_state'], party=True)
    apply_at = _allocate_best(rom, len(application), 0, len(rom.data))
    rom.write(apply_at, application)
    at['apply'] = GBA_BASE + apply_at
    rom.write(at['entry'] - GBA_BASE, _programs(at, 0)['entry'])
    if not owner(rom).get('party_shifted'):
        raise RomError('Tera Shift party marker was not installed')
    if all(struct.pack('<I', GBA_BASE + previous + bit) not in rom.data for bit in (0, 1)):
        rom.release(previous, previous + old_size)
    return {'allocated_bytes': len(application), 'party_marker': PARTY_SHIFTED}


def validate(project):
    rom = project.rom
    if _uses_native_experience(rom) and rom.read(ENTRY, len(BEFORE)) == BEFORE and all(
            rom.read(site, 4) == struct.pack('<I', target) for site, target in HANDOFFS.items()):
        return []
    try:
        owner(rom)
    except (RomError, KeyError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    projected = _dependencies(rom)
    if (rom.read(ENTRY, len(BEFORE)) != BEFORE
            or any(rom.read(site, 4) != struct.pack('<I', target) for site, target in HANDOFFS.items())
            or project.adapter.get_record('species', SPECIES)['abilities'] != [SHIFT] * 3):
        raise RomError('Tera Shift needs the original entry and capture handoffs and native Terapagos')
    parts = _programs(dict.fromkeys(PARTS, 0), projected)
    with rom.transaction('Change Terapagos into its Terastal form on battle entry'):
        at = {name: GBA_BASE + _allocate_best(rom, len(data), 0, len(rom.data))
              for name, data in sorted(parts.items(), key=lambda row: len(row[1]), reverse=True)}
        for name, payload in _programs(at, projected).items():
            rom.write(at[name] - GBA_BASE, payload)
        rom.write(ENTRY, _hook(at['entry']))
        rom.write_pointer(0x1D614D0, at['party'] - GBA_BASE + 1)
        rom.write_pointer(0x1D614D4, at['pc'] - GBA_BASE + 1)
        rom.write_pointer(_description(rom), at['description'] - GBA_BASE)
        owner(rom)
    return {'species': SPECIES, 'shift': SHIFT, 'shell': SHELL,
            'addresses': at, 'rom_bytes': sum(map(len, parts.values()))}


def install_level(project):
    rom = project.rom
    authorize(rom)
    at = owner(rom)
    if not _uses_native_experience(rom):
        raise RomError('Tera Shift EXP calculator dispatch is already installed')
    projected = forms._owner(rom)['projected']
    code = _level(projected, at['stats'])
    limit = EXPERIENCE_CALCULATORS[0] + 4 + (1 << 22)
    with rom.transaction('Keep Terapagos in Terastal form after gaining a battle level'):
        near = _allocate_best(rom, 8, 0, limit)
        entry = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(entry, code)
        rom.write(near, _level_veneer(entry))
        for site in EXPERIENCE_CALCULATORS:
            rom.write(site, _experience_bl(site, GBA_BASE + near))
        if _level_owner(rom, projected, at['stats']) != entry:
            raise RomError('Tera Shift native EXP calculator verification failed')
    return {'calculator': entry, 'veneer': near, 'sites': EXPERIENCE_CALCULATORS, 'runtime_bytes': len(code) + 8}
