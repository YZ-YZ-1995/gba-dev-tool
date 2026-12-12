"""Add two scrolls to the existing evolution-item comparison and stone route."""
import hashlib
from pathlib import Path
import struct

from . import evolution_items as native, legacy_evolution_items as legacy
from .adapters import encode_text
from .dragonize import _allocate_best
from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_replacement

ITEMS = {810: '恶之挂轴', 811: '水之挂轴'}
SPECIES = 1034
TARGETS = {810: 1035, 811: 1036}
OLD_ROWS = [{'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
            for item, target in ((54, 1035), (55, 1036))]
DESCRIPTION = '让熊徒弟进化，沿用进化石使用流程。'
# shortcut: scrolls use the existing consumable stone route until reusable key items are supported.


def code(*, teacup=False):
    instructions = []
    items = (810, 811, 841, 859, 843, 842) if teacup else (810, 811, 841, 859, 842)
    for ident in items:
        instructions += [('ldr', 3, ident), ('h', 0x4299)]
        if ident != 842:
            instructions.append(('b', 0, 'done'))
    return _assemble(instructions + [('label', 'done'), ('h', 0x4770)])


def jump(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def _wrappers(rom):
    return [_bl_target(at + off, rom.read(at + off, 4))
            for at, off in zip(legacy._locations(rom), legacy.PATCH_OFFSETS)]


def wrapper_active(rom, wrapper):
    """Recognize only the exact owned replacement and intact old wrapper tail."""
    try:
        from .native_prism_scale import comparison as prism_comparison

        target = struct.unpack_from('<I', rom.read(wrapper, 8), 4)[0] - GBA_BASE - 1
        return (rom.sha256 == VERIFIED_SHA256
                and (wrapper, wrapper + len(legacy.WRAPPER)) in rom.allocations
                and rom.read(wrapper, 8) == jump(target)
                and rom.read(wrapper + 8, len(legacy.WRAPPER) - 8) == legacy.WRAPPER[8:]
                and (any((target, target + len(payload)) in rom.allocations
                         and rom.read(target, len(payload)) == payload
                         for payload in (code(), code(teacup=True)))
                     or prism_comparison(rom, target)))
    except (RomError, ValueError, struct.error):
        return False


def active(rom):
    try:
        return legacy.active(rom) and all(wrapper_active(rom, at) for at in _wrappers(rom))
    except (RomError, ValueError, struct.error):
        return False


def validate(project):
    try:
        rom = project.rom
        rows = project.adapter.get_record('evolutions', SPECIES)['evolutions']
        marked = any(row['method'] == 7 and row['parameter'] in ITEMS for row in rows)
        count = project.adapter.catalogs.tables['items']['count']
        for item in ITEMS:
            if item < count:
                row = project.adapter.get_record('items', item)
                at = project.adapter.catalogs._item_offset() + item * 44
                marked |= (row['item_type'] == 1 or row['description'] == DESCRIPTION
                           or rom.read(at + 28, 4) == struct.pack('<I', native.STONE_CALLBACK))
        if all(rom.read(at, len(before)) == before for at, before, _ in native.HOOKS):
            if marked:
                raise RomError('Scroll metadata exists without evolution-item hooks')
            return []
        locations = legacy._locations(rom)
        if all((at, at + len(old)) in rom.allocations and rom.read(at, len(old)) == old
               for at, old in zip(locations, native.CODE)):
            if marked or not native._installed(rom):
                raise RomError('Scroll metadata exists without scroll comparison')
            return []
        wrappers = _wrappers(rom)
        if all(rom.read(at, len(legacy.WRAPPER)) == legacy.WRAPPER for at in wrappers):
            if marked or not native._installed(rom):
                raise RomError('Scroll metadata exists without scroll comparison')
            return []
        if not active(rom):
            raise RomError('Scroll comparison or original evolution extension differs')
        for ident, name in ITEMS.items():
            row = project.adapter.get_record('items', ident)
            text = rom.pointer(project.item_addition.offset + ident * 44 + 20)
            description_ok = (row['description'] == DESCRIPTION
                              or matches_replacement(rom, ident, text, encode_text(DESCRIPTION)))
            if (row['name'].strip() != name or not description_ok
                    or not native.is_evolution_item(rom, project.adapter, ident)):
                raise RomError('Scroll identity, callback or description differs')
        rows = project.adapter.get_record('evolutions', SPECIES)['evolutions']
        expected = OLD_ROWS + [{'method': 7, 'qualifier': 0, 'parameter': item,
                               'target': target, 'auxiliary': 0} for item, target in TARGETS.items()]
        if rows[:4] != expected or any(any(row.values()) for row in rows[4:]):
            raise RomError('Kubfu old and added evolution rows differ')
        for ident, name, types in ((1034, '熊徒弟', [1, 1]), (1035, '武道熊师', [1, 17]),
                                    (1036, '武道熊师', [1, 11])):
            row = project.adapter.get_record('species', ident)
            if row['name'].strip() != name or row['types'] != types:
                raise RomError('Kubfu or Urshifu form identity differs')
        return []
    except (RomError, ValueError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Kubfu scrolls: ' + str(error)}]


def install(project):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or not legacy.active(rom):
        raise RomError('Scrolls require the verified five-item evolution extension')
    wrappers = _wrappers(rom)
    if any(rom.read(at, len(legacy.WRAPPER)) != legacy.WRAPPER for at in wrappers):
        raise RomError('Scroll comparator is already changed')
    header = (Path(__file__).resolve().parents[2] /
              'references/ue56-upstream/src/data/pokemon/species_info/gen_8_families.h').read_bytes()
    from .gen9 import load_pack
    if (hashlib.sha256(header).hexdigest() != load_pack()['provenance']['supplemental_reference_files'][
            'src/data/pokemon/species_info/gen_8_families.h']
            or b'{EVO_ITEM, ITEM_SCROLL_OF_DARKNESS, SPECIES_URSHIFU_SINGLE_STRIKE}' not in header
            or b'{EVO_ITEM, ITEM_SCROLL_OF_WATERS,   SPECIES_URSHIFU_RAPID_STRIKE}' not in header):
        raise RomError('Pinned scroll evolution source differs')
    for item, name in ITEMS.items():
        row = adapter.get_record('items', item)
        if (row['name'].strip() != name or row['description'] != '效果待实现'
                or rom.read(project.item_addition.offset + item * 44 + 18, 2) != b'\0\0'
                or rom.read(project.item_addition.offset + item * 44 + 24, 20)
                != rom.source[0xFC2C7C + 181 * 44 + 24:0xFC2C7C + 182 * 44]):
            raise RomError('Scroll differs from its neutral placeholder')
    rows = adapter.get_record('evolutions', SPECIES)['evolutions']
    if rows[:2] != OLD_ROWS or any(any(row.values()) for row in rows[2:]):
        raise RomError('Existing Kubfu evolution rows differ')
    with rom.transaction('Reuse native stone route for two Kubfu scrolls'):
        payload, text = code(), encode_text(DESCRIPTION)
        target = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(target, payload)
        for wrapper in wrappers:
            rom.write(wrapper, jump(target))
        description = _allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(description, text)
        for item in ITEMS:
            at = project.item_addition.offset + item * 44
            rom.write(at + 27, b'\x01')
            rom.write(at + 28, struct.pack('<I', native.STONE_CALLBACK))
            rom.write_pointer(at + 20, description)
        adapter.update_record('evolutions', SPECIES, {'evolutions': OLD_ROWS + [
            {'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
            for item, target in TARGETS.items()]})
        errors = validate(project) + native.validate(project) + legacy.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'items': ITEMS, 'targets': TARGETS, 'code': target, 'description': description,
            'bytes': len(payload) + len(text), 'native_consumable_stone_route': True}
