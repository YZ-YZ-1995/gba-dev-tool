"""Project Ogerpon's held masks onto the existing battle species and move."""
import hashlib
from pathlib import Path
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, ITEM_TABLE, VERIFIED_TEMPLATE, item_layout
from .ogerpon_display import matches_mask_description
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_replacement
from .wind_abilities import _assemble, _call


SPECIES, MOVE, EFFECT, PARAM = 1311, 991, 226, 20
# Item, Chinese name, secondary type, ordinary mask ability.
MASKS = {
    845: ('础石面具', 5, 5),
    846: ('水井面具', 11, 11),
    847: ('火灶面具', 10, 104),
}
PROFILE = bytes(number for _, move_type, ability in MASKS.values() for number in (move_type, ability))
DESCRIPTION = 'Ogerpon携带时改变属性和特性，棘藤棒的属性随面具变化。'
PLACEHOLDER = '效果待实现'

MONS, ACTIVE, ABILITIES = 0x02024084, 0x02024064, 0x0203F000
ATTACKER, CURRENT, DYNAMIC = 0x0202420B, 0x020241EA, 0x0202449C
FORM, MOVE_TYPE = 0x1D00110, 0x1D4B134
HOOKS = (FORM, MOVE_TYPE)
BEFORE = tuple(bytes.fromhex(raw) for raw in ('3449097849003b4a', '10b5124b1b68dc7c'))
MENU = 0x59BE8
MENU_BEFORE = bytes.fromhex('510089188900c918')
MENU_TABLE = 0x59C1C
DEPENDENCIES = (
    (0x1D000F8, FORM),              # Both native introduction and switch-in callers.
    (FORM + 8, 0x1D0011C),
    (0x1D001E4, 0x1D001E8), (0x1D00204, 0x1D00208),
    (MOVE_TYPE + 8, 0x1D4B188),     # Original dynamic precedence and fallback.
    (0x1D4B18C, 0x1D4B194),         # The intervening move table pointer relocates.
    (0x3AD58, 0x3AD7A), (0x4C98C, 0x4C99E),
)
PARTS = ('lookup', 'form', 'move_type', 'description')
MAGIC = b'OGERM01\0'
DIRECTORY = struct.Struct('<4I')
SOURCE = Path(__file__).resolve().parents[2] / 'references'
SOURCE_HASHES = {
    'ue56-upstream/src/data/pokemon/form_change_tables.h': '5eb4f849b1d9668e905338ddf2c2b6e1e21e56da9c9717676efb75ee05d48ee2',
    'ue56-upstream/src/data/pokemon/species_info/gen_9_families.h': '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1',
    'scarlet-violet/src_data_items.h': '107f1b78a457f3a9c48749f325d674b62fe559b0ebfc365db13e82b00b19ecd3',
    'scarlet-violet/src_data_moves_info.h': '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f',
}


def lookup_code(profile):
    # r0 battler -> type or zero, r1 ability, r2 BattlePokemon*.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'none'),
        ('h', 0x2258, 0x4342), ('ldr', 1, MONS), ('h', 0x1852, 0x8811),
        ('ldr', 3, SPECIES), ('h', 0x4299), ('b', 1, 'none'),
        ('h', 0x8DD0), ('ldr', 1, min(MASKS)), ('h', 0x1A40, 0x2802), ('b', 8, 'none'),
        ('h', 0x0040), ('ldr', 3, profile), ('h', 0x5A1B, 0x0A19, 0x0618, 0x0E00, 0x4770),
        ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def form_code(lookup):
    # r0 is the resolved stock ability. Native callers still write its low byte.
    return _assemble([
        ('h', 0xB530, 0x0004), ('ldr', 0, ACTIVE), ('h', 0x7805, 0x0028), *_call(lookup),
        ('h', 0x2800), ('b', 0, 'store'), ('h', 0x3222, 0x7010, 0x000C),
        ('label', 'store'), ('h', 0x0069), ('ldr', 2, ABILITIES), ('h', 0x5254, 0x0020, 0xBD30),
        ('label', 'call'), ('h', 0x4718),
    ])


def move_type_code(lookup):
    # Preserve explicit native dynamic overrides, including Electrify.
    return _assemble([
        ('h', 0xB510), ('ldr', 3, DYNAMIC), ('h', 0x681B, 0x7CDC, 0x233F, 0x421C), ('b', 1, 'stock'),
        ('ldr', 0, CURRENT), ('h', 0x8800), ('ldr', 1, MOVE), ('h', 0x4288), ('b', 1, 'stock'),
        ('ldr', 0, ATTACKER), ('h', 0x7800), *_call(lookup),
        ('h', 0x2800), ('b', 0, 'stock'), ('h', 0xBD10),
        ('label', 'stock'), ('ldr', 3, (GBA_BASE + MOVE_TYPE + 8) | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def menu_code(lookup):
    # The move selector supplies r2=selected move, r5=active battler pointer.
    # Leave the output string cursor in r0, then rejoin the original renderer.
    return _assemble([
        ('h', 0xB507), ('ldr', 1, MOVE), ('h', 0x428A), ('b', 1, 'default'),
        ('h', 0x7828), *_call(lookup), ('h', 0x2800), ('b', 0, 'default'),
        ('h', 0x0003, 0xBC07, 0x001A, 0xBC08, 0x469E),
        ('ldr', 3, GBA_BASE + MENU + 11), ('h', 0x4718),
        ('label', 'default'), ('h', 0xBC07, 0xBC08, 0x469E),
        ('ldr', 3, GBA_BASE + MENU_TABLE), ('h', 0x681B, 0x0051, 0x1889, 0x0089, 0x18C9),
        ('ldr', 3, GBA_BASE + MENU + 9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _programs(at):
    return {
        'lookup': lookup_code(at['lookup'] + len(lookup_code(0))) + PROFILE,
        'form': form_code(at['lookup']) + MAGIC + DIRECTORY.pack(*(at[key] for key in PARTS)),
        'move_type': move_type_code(at['lookup']),
        'description': encode_text(DESCRIPTION),
    }


def _type_lookup(rom, ordinary):
    from .native_ivy_cudgel_transform import type_lookup

    return type_lookup(rom, ordinary)


def _hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', target + 1)


def _dependencies(rom):
    from .native_terastal_moves import dynamic_dependency

    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[at:at + len(raw)] for at, raw in zip(HOOKS, BEFORE)) != BEFORE):
        raise RomError('Ogerpon masks require the verified native battle dispatch')
    for start, end in DEPENDENCIES:
        if dynamic_dependency(rom, start, end) != rom.source[start:end]:
            raise RomError(f'Ogerpon mask native dependency differs at {start:#x}')


def _check_records(rom, installed, description=None):
    species = rom.pointer(0x1BC) + 28 * SPECIES
    abilities = rom.pointer(0x1D73A50) + 6 * SPECIES
    move = rom.pointer(0x4E9F0) + 12 * MOVE
    if (rom.read(species + 6, 2) != b'\x0c\x0c'
            or rom.read(abilities, 6) != struct.pack('<3H', 128, 128, 128)
            or rom.read(move, 12) != bytes.fromhex('00640c640a00000072000009')):
        raise RomError('Ogerpon base typing, Defiant or Ivy Cudgel differs')

    table, count = item_layout(rom)
    item_count = 800 + count
    if item_count <= max(MASKS):
        raise RomError('Ogerpon mask item slots are absent')
    rows = rom.read(table, item_count * ITEM_STRIDE)
    equipped = {item for item, effect in enumerate(rows[18::ITEM_STRIDE]) if effect == EFFECT}
    if equipped != (set(MASKS) if installed else set()):
        raise RomError('Ogerpon mask effect ownership differs')
    template = ITEM_TABLE + VERIFIED_TEMPLATE * ITEM_STRIDE
    tail = rom.source[template + 24:template + ITEM_STRIDE]
    placeholder = encode_text(PLACEHOLDER)
    for item, (name, _, _) in MASKS.items():
        row = table + item * ITEM_STRIDE
        payload = rom.read(row, ITEM_STRIDE)
        expected_effect = bytes((EFFECT, PARAM)) if installed else b'\0\0'
        if (decode_text(payload[:14]) != name or struct.unpack_from('<HH', payload, 14) != (item, 0)
                or payload[18:20] != expected_effect or payload[24:] != tail):
            raise RomError(f'Ogerpon mask item record differs for {item}')
        text = rom.pointer(row + 20)
        if installed and text + GBA_BASE != description:
            raise RomError(f'Ogerpon mask description ownership differs for {item}')
        if not installed and rom.read(text, len(placeholder)) != placeholder:
            raise RomError(f'Ogerpon mask item {item} no longer uses the original placeholder')
    return table


def _form_hook(rom, site):
    from .native_tauros_form import saved_hook

    return saved_hook(rom, site)


def _owner(rom):
    start = struct.unpack_from('<I', _form_hook(rom, FORM), 4)[0] - GBA_BASE - 1
    directory = start + len(form_code(0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Ogerpon mask runtime directory differs')
    at = dict(zip(PARTS, DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))))
    if at['form'] != GBA_BASE + start or len(set(at.values())) != len(PARTS):
        raise RomError('Ogerpon mask runtime addresses differ')
    programs = _programs(at)
    programs['move_type'] = move_type_code(_type_lookup(rom, at['lookup']))
    for key, blob in programs.items():
        pos = at[key] - GBA_BASE
        if (pos & 3 or (pos, pos + len(blob)) not in rom.allocations
                or rom.read(pos, len(blob)) != blob
                and not (key == 'description' and (matches_replacement(rom, min(MASKS), pos, blob)
                                                   or matches_mask_description(rom, pos, len(blob))))):
            raise RomError(f'Ogerpon complete owned {key} differs')
    if tuple(_form_hook(rom, site) for site in HOOKS) != (_hook(at['form']), _hook(at['move_type'])):
        raise RomError('Ogerpon mask native dispatch differs')
    _dependencies(rom)
    return at, _check_records(rom, True, at['description'])


def _menu_owner(rom, lookup):
    for start, end in ((0x59BB0, MENU), (MENU + 8, MENU_TABLE), (MENU_TABLE + 4, 0x59C28)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Ogerpon move menu native dependency differs at {start:#x}')
    if rom.pointer(MENU_TABLE) != rom.pointer(0x4E9F0):
        raise RomError('Ogerpon move menu and battles disagree on the move table')
    original = _form_hook(rom, MENU)
    start = struct.unpack_from('<I', original, 4)[0] - GBA_BASE - 1
    payload = menu_code(_type_lookup(rom, lookup))
    if (start & 3 or (start, start + len(payload)) not in rom.allocations
            or rom.read(start, len(payload)) != payload or original != _hook(GBA_BASE + start)):
        raise RomError('Ogerpon move menu complete owner differs')
    return start


def recognized(rom, item):
    if item not in MASKS:
        return False
    try:
        _owner(rom)
        return True
    except (RomError, ValueError, struct.error):
        return False


def approved_references(rom):
    try:
        at, table = _owner(rom)
        refs = {site + 4: struct.unpack('<I', rom.read(site + 4, 4))[0] for site in HOOKS}
        refs.update({table + item * ITEM_STRIDE + 20: at['description'] for item in MASKS})
        if rom.read(MENU, 8) != MENU_BEFORE:
            _menu_owner(rom, at['lookup'])
            refs[MENU + 4] = struct.unpack('<I', rom.read(MENU + 4, 4))[0]
        return refs
    except (RomError, ValueError, struct.error):
        return {}


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[at:at + len(raw)] for at, raw in zip(HOOKS, BEFORE)) != BEFORE
            or rom.source[MENU:MENU + 8] != MENU_BEFORE):
        raise RomError('Ogerpon masks require the verified native hook bytes')
    if any(hashlib.sha256((SOURCE / path).read_bytes()).hexdigest() != expected
           for path, expected in SOURCE_HASHES.items()):
        raise RomError('Ogerpon mask pinned rules differ')
    for site in (*HOOKS, MENU):
        if not rom._writable(site, site + 8):
            rom.authorize(site, site + 8, 'Ogerpon mask form and Ivy Cudgel')


def validate(project):
    rom = project.rom
    try:
        menu = rom.read(MENU, 8) != MENU_BEFORE
        if menu or tuple(rom.read(site, 8) for site in HOOKS) != BEFORE:
            at, _ = _owner(rom)
            if menu:
                _menu_owner(rom, at['lookup'])
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Ogerpon masks: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if tuple(rom.read(site, 8) for site in HOOKS) != BEFORE:
        raise RomError('Ogerpon masks require the untouched native dispatch')
    table = _check_records(rom, False)
    sizes = {key: len(blob) for key, blob in _programs(dict.fromkeys(PARTS, 0)).items()}
    with rom.transaction('Add Ogerpon held mask battle forms and Ivy Cudgel types'):
        at = {key: GBA_BASE + _allocate_best(rom, sizes[key], 0, len(rom.data))
              for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, blob in _programs(at).items():
            rom.write(at[key] - GBA_BASE, blob)
        for site, key in zip(HOOKS, ('form', 'move_type')):
            rom.write(site, _hook(at[key]))
        for item in MASKS:
            row = table + item * ITEM_STRIDE
            rom.write(row + 18, bytes((EFFECT, PARAM)))
            rom.write_pointer(row + 20, at['description'] - GBA_BASE)
        _owner(rom)
    return {'items': list(MASKS), 'move': MOVE, 'addresses': at, 'bytes': sum(sizes.values()), 'extra_ram': 0}


def install_menu(project):
    rom = project.rom
    authorize(rom)
    at, _ = _owner(rom)
    if rom.read(MENU, 8) != MENU_BEFORE:
        raise RomError('Ogerpon move menu requires the untouched native renderer')
    payload = menu_code(at['lookup'])
    with rom.transaction('Show Ivy Cudgel mask types in the native move selector'):
        start = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(start, payload)
        rom.write(MENU, _hook(GBA_BASE + start))
        _menu_owner(rom, at['lookup'])
    return {'move': MOVE, 'address': start, 'bytes': len(payload)}
