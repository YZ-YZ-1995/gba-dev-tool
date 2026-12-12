"""Keep Artisan Poltchageist and Masterpiece Sinistcha in the native save records."""

from hashlib import sha256
import struct

from . import evolution_items, kubfu_scrolls
from .adapters import encode_text
from .dragonize import _allocate_best
from .native_primeape_evolution import STORAGE
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_replacement
from .wind_abilities import _assemble, _jump, hook


POLTCHAGEIST, SINISTCHA, TAG = 1306, 1307, 0x71D1
ITEM, ORDINARY_ITEM, ITEM_NAME = 843, 842, '杰作茶碗'
DESCRIPTION = '高档货的斯魔茶使用后会进化。'
HABITAT, SLOT = (34, 55), 0x9C18FC
METHOD, NATIVE = 0x1F081E0, 0x09F0564A
PASSED, FAILED = 0x09F055E8, 0x09F05628
BEFORE = struct.pack('<I', NATIVE)
MAGIC = b'TEAFORM1'
DIRECTORY = struct.Struct('<8s2I')
SOURCE_SHA = '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'


def wild_code():
    # The existing PID provides a 1% split without adding a random draw.
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, POLTCHAGEIST), ('h', 0x4291), ('b', 1, 'done'),
        ('h', 0x8801 | (STORAGE // 2 << 6), 0x2900), ('b', 1, 'done'),
        ('h', 0x6801, 0x0C09), ('ldr', 2, 656), ('h', 0x4291), ('b', 2, 'done'),
        ('ldr', 1, TAG), ('h', 0x8001 | (STORAGE // 2 << 6)),
        ('label', 'done'), ('h', 0x4770),
    ])


def method_code():
    # The method 7 dispatch holds the row in r5, species in ip and saved mon in sl.
    # The stack supplies the already normalized item mode and requested item.
    return _assemble([
        ('h', 0x886B, 0x4662), ('ldr', 1, POLTCHAGEIST), ('h', 0x428A), ('b', 1, 'stock'),
        ('ldr', 1, ORDINARY_ITEM), ('h', 0x428B), ('b', 1, 'stock'),
        ('h', 0x9B04, 0x2B01), ('b', 8, 'fail'),
        ('h', 0x4652, 0x8802 | (STORAGE // 2 << 6) | (2 << 3)),
        ('ldr', 1, TAG), ('h', 0x428A), ('ldr', 3, ORDINARY_ITEM), ('b', 1, 'compare'),
        ('h', 0x3301),
        ('label', 'compare'), ('h', 0x9A05, 0x4293), ('b', 1, 'fail'),
        *_jump(PASSED),
        ('label', 'fail'), *_jump(FAILED),
        ('label', 'stock'), *_jump(NATIVE),
    ])


def _checked_code(rom, offset, code):
    if offset % 4 or (offset, offset + len(code)) not in rom.allocations or rom.read(offset, len(code)) != code:
        raise RomError('Artisan tea runtime differs')


def owns_dispatch(rom):
    if rom.read(METHOD, 4) == BEFORE:
        return False
    _checked_code(rom, rom.pointer(METHOD), method_code())
    return True


def recognize_wild(rom, address):
    _checked_code(rom, address - GBA_BASE, wild_code())
    return address


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[METHOD:METHOD+4] != BEFORE:
        raise RomError('Artisan tea requires the original stone evolution dispatch')
    if not rom._writable(METHOD, METHOD + 4):
        rom.authorize(METHOD, METHOD + 4, 'Distinguish the two teacups in native stone evolution')


def _species_checks(project):
    rom = project.rom
    national = rom.pointer(0x6D448)
    for ident, dex in ((POLTCHAGEIST, 1012), (SINISTCHA, 1013)):
        if rom.read(national + (ident - 1) * 2, 2) != struct.pack('<H', dex):
            raise RomError('Artisan tea species identity differs')
    row = {'method': 7, 'qualifier': 0, 'parameter': ORDINARY_ITEM, 'target': SINISTCHA, 'auxiliary': 0}
    rows = project.adapter.get_record('evolutions', POLTCHAGEIST)['evolutions']
    if rows[0] != row or any(any(other.values()) for other in rows[1:]):
        raise RomError('The native teacup evolution row differs')
    table = project.wild_encounters._tables.get(SLOT - 5 * 4)
    if table is None or table['maps'] != [HABITAT] or rom.read(SLOT, 4) != struct.pack('<BBH', 55, 60, POLTCHAGEIST):
        raise RomError('Artisan tea wild habitat differs')


def validate(project):
    from . import native_prism_scale, native_tatsugiri_pose

    rom, adapter = project.rom, project.adapter
    try:
        active = owns_dispatch(rom)
        if not active:
            if adapter.catalogs.tables['items']['count'] > ITEM:
                at = adapter.catalogs._item_offset() + ITEM * 44
                if rom.read(at + 28, 4) == struct.pack('<I', evolution_items.STONE_CALLBACK):
                    raise RomError('Masterpiece Teacup exists without its form dispatch')
            return []
        _species_checks(project)
        if not native_tatsugiri_pose.routes(rom).get('tea'):
            raise RomError('Artisan Poltchageist wild stamp is absent')
        for wrapper in kubfu_scrolls._wrappers(rom):
            target = rom.pointer(wrapper + 4) - 1
            if not native_prism_scale.comparison(rom, target):
                _checked_code(rom, target, kubfu_scrolls.code(teacup=True))
        row = adapter.get_record('items', ITEM)
        text = rom.pointer(project.item_addition.offset + ITEM * 44 + 20)
        description_ok = (row['description'] == DESCRIPTION
                          or matches_replacement(rom, ITEM, text, encode_text(DESCRIPTION)))
        if (not description_ok or not evolution_items.is_evolution_item(rom, adapter, ITEM)
                or adapter.get_record('species', POLTCHAGEIST)['items'] != [0, ITEM]):
            raise RomError('Masterpiece Teacup item or rare wild carrier differs')
        for start, end in ((0x1F0564A, 0x1F0565A), (0x1F055E8, 0x1F0562A)):
            if rom.read(start, end - start) != rom.source[start:end]:
                raise RomError('Native stone evolution branch differs')
        return native_prism_scale.validate(project)
    except (RomError, ValueError, IndexError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Artisan tea: {error}'}]


def install(project):
    from . import native_squawkabilly_plumage as wild, native_tatsugiri_pose
    from .gen9_assets import SOURCE_ROOT

    rom, adapter = project.rom, project.adapter
    authorize(rom)
    source = (SOURCE_ROOT / 'src/data/pokemon/species_info/gen_9_families.h').read_bytes()
    if (sha256(source).hexdigest() != SOURCE_SHA or
            b'{EVO_ITEM, ITEM_MASTERPIECE_TEACUP, SPECIES_SINISTCHA_MASTERPIECE}' not in source):
        raise RomError('Pinned Artisan evolution source differs')
    _species_checks(project)
    species = adapter.get_record('species', POLTCHAGEIST)
    item = adapter.get_record('items', ITEM)
    if species['items'] != [0, 0] or item['name'].strip() != ITEM_NAME or item['description'] != '效果待实现':
        raise RomError('Existing Artisan tea item or wild held slot differs')
    tauros, _ = wild._tauros(rom)
    old_wild, poses = wild._wild_owner(rom, tauros)
    if not poses or poses.get('tea') or owns_dispatch(rom) or not kubfu_scrolls.active(rom):
        raise RomError('Artisan tea requires the installed pose and stone controllers')
    wrappers = kubfu_scrolls._wrappers(rom)
    comparison = kubfu_scrolls.code(teacup=True)
    with rom.transaction('Add the Artisan tea forms and Masterpiece Teacup'):
        def place(code):
            start = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(start, code)
            return start

        rom.release(old_wild, old_wild + len(wild._stamp(tauros, poses['wild'])) + native_tatsugiri_pose.DIRECTORY.size)
        stamp = GBA_BASE + place(wild_code())
        trailer = DIRECTORY.pack(MAGIC, poses['tag'], stamp)
        rom.write(wild.WILD_RETURN, hook(place(wild._stamp(tauros, poses['wild'], stamp) + trailer)))
        rom.write_pointer(METHOD, place(method_code()))
        compare_at = place(comparison)
        for wrapper in wrappers:
            rom.write(wrapper, kubfu_scrolls.jump(compare_at))

        index = adapter.catalogs._item_offset() + ITEM * 44
        rom.write(index + 27, b'\x01')
        rom.write(index + 28, struct.pack('<I', evolution_items.STONE_CALLBACK))
        adapter.update_record('items', ITEM, {'description': DESCRIPTION})
        adapter.update_record('species', POLTCHAGEIST, {'items': [0, ITEM]})
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'wild_map': HABITAT, 'item': ITEM, 'tag': TAG, 'species': (POLTCHAGEIST, SINISTCHA)}
