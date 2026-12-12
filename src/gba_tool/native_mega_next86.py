"""Next86 battle-only Mega profiles using each base species' primary ability."""

import struct

from . import native_mega_feraligatr as megas, native_mega_tatsugiri as tatsugiri
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, ITEM_TABLE, item_layout
from .native_mega_profile_abilities import ABILITY_OFFSET, HEATRAN_ABILITY, TATSUGIRI_ABILITY
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble


PROFILES = (
    dict(species=538, stone=769, key='heatran_text', name='席多蓝恩',
         stats=(91, 120, 106, 67, 175, 141, 10, 8),
         ordinary=(91, 90, 106, 77, 130, 106, 10, 8), abilities=(18, 18, 49), weight=4300),
    dict(species=544, stone=770, key='darkrai_text', name='达克莱伊',
         stats=(70, 120, 130, 85, 165, 130, 17, 17),
         ordinary=(70, 90, 90, 125, 135, 90, 17, 17), abilities=(123, 123, 123), weight=505),
    dict(species=967, stone=771, key='zygarde_text', name='基格尔德',
         stats=(216, 70, 91, 100, 216, 85, 16, 4),
         ordinary=(216, 100, 121, 85, 91, 95, 16, 4), abilities=(211, 211, 211), weight=6100),
    dict(species=854, stone=245, key='magearna_text', name='玛机雅娜',
         stats=(80, 125, 115, 95, 170, 115, 8, 23),
         ordinary=(80, 95, 115, 65, 130, 115, 8, 23), abilities=(220, 220, 220), weight=805),
    dict(species=1075, stone=246, key='zeraora_text', name='捷拉奥拉',
         stats=(88, 157, 75, 153, 147, 80, 13, 13),
         ordinary=(88, 112, 75, 143, 102, 80, 13, 13), abilities=(10, 10, 10), weight=445),
)
STONES = tuple(profile['stone'] for profile in PROFILES)
PRICE = 10000
LOCATION = '古辰镇商店'
MAGIC = b'NEXT86M1'
LEGACY_DARKRAI = struct.pack('<4H', 0xFB, 693, 1107, 0)


def _bank(heatran_ability=PROFILES[0]['abilities'][0]):
    return b''.join(megas.PROFILE.pack(row['species'], row['stone'],
                                     heatran_ability if index == 0 else row['abilities'][0],
                                     row['weight'], bytes(row['stats']))
                    for index, row in enumerate(PROFILES)) + bytes(2)


def _finder(previous, bank):
    # r0/r1 pass through untouched to the earlier finder for all prior forms.
    return _assemble([
        ('ldr', 2, bank), ('label', 'row'), ('h', 0x8813, 0x2B00), ('b', 0, 'previous'),
        ('h', 0x4298), ('b', 0, 'found'), ('h', 0x3210), ('b', 14, 'row'),
        ('label', 'found'), ('h', 0x0010, 0x4770),
        ('label', 'previous'), ('ldr', 3, previous | 1), ('h', 0x4718),
    ]) + MAGIC


def _item_row(rom, profile, description=0):
    ident = profile['stone']
    start = ITEM_TABLE + ITEM_STRIDE * ident
    original = rom.source[start:start+ITEM_STRIDE]
    expected = bytearray(original)
    label = encode_text('New Item' if ident >= 769 else '？？？？？？？？', 14)
    if original[:14] != label or original[16:20] != bytes(4) or original[40:] != bytes(4):
        raise RomError(f'Next86 stone {ident} requires an unused source row')
    if description:
        expected[:14] = encode_text(profile['name']+'石', 14)
        struct.pack_into('<HB', expected, 16, PRICE, 139)
        struct.pack_into('<I', expected, 20, description)
        struct.pack_into('<I', expected, 40, profile['species'])
    return bytes(expected)


def _description(profile):
    return encode_text(f'让{profile["name"]}{{换行}}在战斗中{{换行}}超级进化。')


def _item_field(rom, ident):
    table, _ = item_layout(rom)
    return table+ITEM_STRIDE*ident


def _evolution_field(rom, species):
    return rom.pointer(0x1D0020C) + 40*species


def _evolution_row(profile, installed):
    row = LEGACY_DARKRAI if profile['species'] == 544 else b''
    if installed:
        row += struct.pack('<4H', 0xFB, profile['stone'], profile['species'], 0)
    return row.ljust(40, b'\0')


def _validate_species(rom, profile, installed):
    species = profile['species']
    names = rom.pointer(0x144)
    stats = rom.pointer(0x1BC)
    abilities = rom.pointer(0x1D73A50)
    if (rom.read(names+11*species, 11) != encode_text(profile['name'], 11)
            or rom.read(stats+28*species, 8) != bytes(profile['ordinary'])
            or rom.read(abilities+6*species, 6) != struct.pack('<3H', *profile['abilities'])
            or rom.read(_evolution_field(rom, species), 40) != _evolution_row(profile, installed)):
        raise RomError(f'Next86 Mega ordinary species or stone evolution {species} differs')


def _unused(rom):
    stats = rom.pointer(0x1BC)
    evolution = rom.pointer(0x1D0020C)
    allocations = dict(rom.allocations)
    held_items = {_item for species in range((allocations[stats]-stats)//28)
                  for _item in struct.unpack('<2H', rom.read(stats+28*species+12, 4))}
    if held_items.intersection(STONES):
        raise RomError('A Next86 stone slot is already occupied by a wild held item')
    targets = {profile['species'] for profile in PROFILES}
    for method, parameter, target, _ in struct.iter_unpack('<4H', rom.read(evolution, allocations[evolution]-evolution)):
        # 0x10 takes a move ID. The three Ancient Power rows use move 246.
        if method not in (0, 0x10) and parameter in STONES:
            raise RomError('A Next86 stone slot is already used in the evolution table')
        if 0xFA <= method <= 0xFD and target in targets:
            raise RomError('A Next86 Mega target is already used by a foreign evolution')
    for profile in PROFILES:
        _validate_species(rom, profile, False)
        if rom.read(_item_field(rom, profile['stone']), ITEM_STRIDE) != _item_row(rom, profile):
            raise RomError(f'Next86 stone row {profile["stone"]} is already in use')


def profile_owner(rom, at, base):
    from . import coin_shop

    start = at['find']-GBA_BASE
    size = len(_finder(0, 0))
    if (start, start+size) not in rom.allocations or rom.read(start+size-len(MAGIC), len(MAGIC)) != MAGIC:
        if coin_shop.has_next86_stones(rom):
            raise RomError('Next86 Mega stones lack their complete profile owner')
        return {}
    if not coin_shop.has_next86_stones(rom):
        raise RomError('Next86 Mega profiles lack their Oldale mart inventory')
    bank, previous = struct.unpack('<2I', rom.read(start+size-len(MAGIC)-8, 8))
    previous &= ~1
    updated = rom.read(bank-GBA_BASE+ABILITY_OFFSET, 2) == struct.pack('<H', HEATRAN_ABILITY)
    payloads = {
        'find': _finder(previous, bank),
        'find_prior': megas.find_latest_code(at['find_legacy'], at['profile_latest']),
        'next86_profiles': _bank(HEATRAN_ABILITY) if updated else _bank(),
    }
    at.update(find_prior=previous, next86_profiles=bank)
    payloads['profile_latest'], at['tatsugiri_text'] = tatsugiri.profile_owner(
        rom, at, base['profile_latest'], TATSUGIRI_ABILITY if updated else tatsugiri.ABILITY)
    if not at['tatsugiri_text']:
        raise RomError('Next86 Mega requires the existing Tatsugiri bank')
    for profile in PROFILES:
        _validate_species(rom, profile, True)
        item = _item_field(rom, profile['stone'])
        text = rom.pointer(item+20)+GBA_BASE
        if rom.read(item, ITEM_STRIDE) != _item_row(rom, profile, text):
            raise RomError(f'Next86 Mega stone {profile["stone"]} differs')
        at[profile['key']] = text
        payloads[profile['key']] = _description(profile)
    return payloads


def approved_references(rom, at):
    finder = at['find']-GBA_BASE+len(_finder(0, 0))-len(MAGIC)-8
    previous = megas.find_latest_code(at['find_legacy'], at['profile_latest'])
    result = {finder: at['next86_profiles'], finder+4: at['find_prior']+1,
              at['find_prior']-GBA_BASE+len(previous)-8: at['find_legacy']+1,
              at['find_prior']-GBA_BASE+len(previous)-4: at['profile_latest']}
    result.update({_item_field(rom, profile['stone'])+20: at[profile['key']] for profile in PROFILES})
    return result


def install(project):
    from . import coin_shop

    rom = project.rom
    at = megas._owner(rom)
    if not at.get('tatsugiri_text') or 'heatran_text' in at:
        raise RomError('Next86 Mega requires the existing next85 Mega runtime')
    _unused(rom)

    def put(data):
        pos = _allocate_best(rom, len(data), 0, len(rom.source))
        rom.write(pos, data)
        return GBA_BASE+pos

    with rom.transaction('Install next86 Mega profiles and stones'):
        bank = put(_bank())
        finder = put(_finder(at['find'], bank))
        directory_cell = at['directory']-GBA_BASE+megas.PARTS_V9.index('find')*4
        rom.write_pointer(directory_cell, finder-GBA_BASE)
        rom.write(at['party']-GBA_BASE, megas.party_code_v2(finder, dual=True))
        for profile in PROFILES:
            rom.write(_evolution_field(rom, profile['species']), _evolution_row(profile, True))
            text = put(_description(profile))
            rom.write(_item_field(rom, profile['stone']), _item_row(rom, profile, text))
        coin_shop.add_next86_stones(project)
        if 'heatran_text' not in megas._owner(rom):
            raise RomError('Next86 Mega profiles did not reach the native engine')
    return {'profiles': [dict(species=p['species'], stone=p['stone'], name=p['name'],
                              stats=p['stats'], ability=p['abilities'][0]) for p in PROFILES],
            'location': LOCATION, 'price': PRICE, 'checkout_entries_enabled': sorted(STONES)}
