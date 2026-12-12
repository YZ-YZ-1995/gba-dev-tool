"""Let Feebas use the existing Prism Scale in the native bag evolution menu."""

import struct

from . import evolution_items, kubfu_scrolls
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, ITEM_TABLE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .species_addition import NATIONAL_MAP
from .wind_abilities import _assemble, _jump


ITEM, FEEBAS, MILOTIC = 555, 328, 329
NAME = '美丽鳞片'
SHOP_MAP, SHOP_ACTOR, SHOP_SCRIPT, SHOP_STOCK = (13, 19), 0x5322EC, 0xF55BF0, 0x1865D20
SHOP_INVENTORY = (187, 199, 521, 510, 201, 522, 523, 218, 524, 527, 526, ITEM, 525,
                  192, 193, 587, 588, 195, 197, 0)
EVO_KEYS = ('method', 'qualifier', 'parameter', 'target', 'auxiliary')
LEGACY = tuple(dict(zip(EVO_KEYS, row)) for row in ((15, 0, 170, MILOTIC, 0), (6, 0, ITEM, MILOTIC, 0)))
BAG_USE = dict(zip(EVO_KEYS, (7, 0, ITEM, MILOTIC, 0)))


def _program(prior, *, legacy=False):
    # The shared stone comparator receives the item in r1 and returns its equality flags.
    # The prior comparator returns through LR. Keep the old allocation size for journal upgrades.
    transfer = _jump(prior) if legacy else [('ldr', 3, prior | 1), ('h', 0x4718, 0x46C0, 0x46C0, 0x46C0)]
    return _assemble([
        ('ldr', 3, ITEM), ('h', 0x4299), ('b', 0, 'accepted'), *transfer,
        ('label', 'accepted'), ('h', 0x4770),
    ])


PRIOR_LITERAL = _program(GBA_BASE).index(struct.pack('<I', GBA_BASE | 1))


def _owns(rom, at, code):
    return at % 4 == 0 and (at, at + len(code)) in rom.allocations and rom.read(at, len(code)) == code


def _stock_comparison(rom, at):
    return _owns(rom, at, kubfu_scrolls.code(teacup=True))


def comparison(rom, at):
    if (at, at + len(_program(GBA_BASE))) not in rom.allocations:
        return False
    prior = rom.pointer(at + PRIOR_LITERAL) - 1
    return _stock_comparison(rom, prior) and any(
        _owns(rom, at, _program(GBA_BASE + prior, legacy=legacy)) for legacy in (False, True))


def _active(rom):
    targets = {rom.pointer(wrapper + 4) - 1 for wrapper in kubfu_scrolls._wrappers(rom)}
    approved = {at for at in targets if comparison(rom, at)}
    if approved and targets != approved:
        raise RomError('Prism Scale comparison differs between the two bag paths')
    return bool(approved)


def _item_row(rom):
    return item_layout(rom)[0] + ITEM * ITEM_STRIDE


def _original_item(rom):
    offset = ITEM_TABLE + ITEM * ITEM_STRIDE
    return rom.source[offset:offset + ITEM_STRIDE]


def _active_item(rom):
    row = bytearray(_original_item(rom))
    row[27] = 1
    struct.pack_into('<I', row, 28, evolution_items.STONE_CALLBACK)
    return bytes(row)


def owns_item(rom):
    return (rom.sha256 == VERIFIED_SHA256
            and rom.read(_item_row(rom), ITEM_STRIDE) == _active_item(rom)
            and _active(rom))


def _check_shop(rom):
    from .native_champions_mega_pickup import MAP_GROUPS

    group, index = SHOP_MAP
    header = rom.pointer(rom.pointer(MAP_GROUPS + 4 * group) + 4 * index)
    map_events = rom.pointer(header + 4)
    inventory = struct.pack(f'<{len(SHOP_INVENTORY)}H', *SHOP_INVENTORY)
    if (rom.pointer(map_events + 4) + 3 * 24 != SHOP_ACTOR
            or rom.read(SHOP_ACTOR, 24) != rom.source[SHOP_ACTOR:SHOP_ACTOR + 24]
            or rom.pointer(SHOP_ACTOR + 16) != SHOP_SCRIPT
            or rom.read(SHOP_SCRIPT, 22) != rom.source[SHOP_SCRIPT:SHOP_SCRIPT + 22]
            or rom.pointer(SHOP_SCRIPT + 9) != SHOP_STOCK
            or rom.read(SHOP_STOCK, len(inventory)) != inventory):
        raise RomError('Prism Scale requires the verified Lilycove evolution item shop')


def _check(project, *, installed):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or rom.read(NATIONAL_MAP + 2 * (FEEBAS - 1), 4) != struct.pack('<2H', 349, 350):
        raise RomError('Prism Scale needs the verified Feebas and Milotic IDs')
    expected = (*LEGACY, BAG_USE) if installed else LEGACY
    rows = project.adapter.get_record('evolutions', FEEBAS)['evolutions']
    if tuple(rows[:len(expected)]) != expected or any(any(row.values()) for row in rows[len(expected):]):
        raise RomError('Feebas evolution rows differ')
    item = project.adapter.get_record('items', ITEM)
    record = _active_item(rom) if installed else _original_item(rom)
    if item['name'].strip() != NAME or item['price'] != 2000 or rom.read(_item_row(rom), ITEM_STRIDE) != record:
        raise RomError('Prism Scale item identity or callback differs')
    if installed != _active(rom):
        raise RomError('Prism Scale bag route and native comparator disagree')
    _check_shop(rom)


def validate(project):
    rom = project.rom
    try:
        changed_item = rom.read(_item_row(rom), ITEM_STRIDE) != _original_item(rom)
        changed_evolution = BAG_USE in project.adapter.get_record('evolutions', FEEBAS)['evolutions']
        if changed_item or changed_evolution or _active(rom):
            _check(project, installed=True)
        return []
    except (RomError, ValueError, IndexError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Prism Scale: {error}'}]


def repair(project):
    rom = project.rom
    _check(project, installed=True)
    targets = {rom.pointer(wrapper + 4) - 1 for wrapper in kubfu_scrolls._wrappers(rom)}
    if len(targets) != 1:
        raise RomError('Prism Scale requires exactly one shared comparator')
    at, = targets
    prior = GBA_BASE + rom.pointer(at + PRIOR_LITERAL) - 1
    if _owns(rom, at, _program(prior)):
        return False
    with rom.transaction('Preserve the comparison return address for native bags'):
        rom.write(at, _program(prior))
        _check(project, installed=True)
    return True


def install(project):
    rom = project.rom
    _check(project, installed=False)
    wrappers = kubfu_scrolls._wrappers(rom)
    old_targets = {rom.pointer(wrapper + 4) - 1 for wrapper in wrappers}
    if len(old_targets) != 1 or not _stock_comparison(rom, min(old_targets)):
        raise RomError('Prism Scale requires the shared Masterpiece Teacup comparator')
    program = _program(GBA_BASE + min(old_targets))
    with rom.transaction('Let Feebas evolve with the existing Prism Scale in the native bag'):
        at = _allocate_best(rom, len(program), 0, len(rom.data))
        rom.write(at, program)
        for wrapper in wrappers:
            rom.write(wrapper, kubfu_scrolls.jump(at))
        item = _item_row(rom)
        rom.write(item + 27, _active_item(rom)[27:32])
        project.adapter.update_record('evolutions', FEEBAS, {'evolutions': [*LEGACY, BAG_USE]})
        _check(project, installed=True)
    return {'item': ITEM, 'species': FEEBAS, 'target': MILOTIC, 'runtime_bytes': len(program),
            'existing_shop_map': SHOP_MAP, 'price': 2000}
