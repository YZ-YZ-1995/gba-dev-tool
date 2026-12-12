"""Add Gimmighoul coins to the existing Oldale Town mart inventories."""
from hashlib import sha256
import struct

from .item_numbering import current_id
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

COIN, PRICE = 1106, 50
BATTLE_ITEMS = {835: ('清净坠饰', 30000, 221), 838: ('密探斗篷', 20000, 220),
                839: ('机变骰子', 20000, 222), 840: ('妖精之羽', 1000, 80)}
PUNCHING_GLOVE = 837
# Prices match the item rows and the pinned Gen 9 item data.
ADDITIONAL_BATTLE_ITEMS = {834: ('特性护具', 20000, 224), 836: ('模仿香草', 30000, 253)}
EVOLUTION_ITEMS = {812: '庆祝之铠', 814: '咒术之铠', 842: '凡作茶碗',
                   841: '蜜汁苹果', 859: '复合金属'}
SITES = ((0x1FC251, 0x1FC260, (13, 14, 18, 17)),
         (0x1FC26C, 0x1FC27C, (4, 13, 14, 18, 17)))
SCRIPT = bytes.fromhex('6a5a67212a2708662b740006016cc21f088660c21f080f003f2a270809046c020d000e001200110000006c02867cc21f080f003f2a270809046c020004000d000e00120011000000')
CHECKOUT_DISPATCH = (0xE0EF4, 0xE0F04)
CHECKOUT_CODE = (0x16FFF00, 0x16FFF8C)
CHECKOUT_BITMAP = (0x1E0FDF4, 0x1E0FE60)
CHECKOUT_DIGESTS = (
    'c063b6cbc4b8a411b68eda26ebff1cf58b9311e88d7d0caae58757d8eb275b1c',
    'eb688fdfc5e38526def941c83a6ad62be4025af11bd7f3cab0897aa0f9ee0c62',
    '7e55bda1de466c5f0711f424b67fac8281d70af8d441009bef38cc639d44ae23',
)
NEXT86_CHECKOUT_BITS = {0x1E0FDFF: 0x0E, 0x1E0FE41: 0x60}


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[0x1FC240:0x1FC288] != SCRIPT
            or rom.source[0x6CDF68:0x6CDF6C] != struct.pack('<I', GBA_BASE + 0x1FC240)):
        raise RomError('Oldale mart script or map object differs from verified source')
    regions = CHECKOUT_DISPATCH, CHECKOUT_CODE, CHECKOUT_BITMAP
    if tuple(sha256(rom.source[a:b]).hexdigest() for a, b in regions) != CHECKOUT_DIGESTS:
        raise RomError('The native mart checkout and purchase bitmap differ from verified source')
    for site, _, _ in SITES:
        rom.authorize(site + 1, site + 5, 'Oldale mart inventory pointer')
    for at in NEXT86_CHECKOUT_BITS:
        rom.authorize(at, at + 1, 'Native mart checkout permissions for next86 stones')


def _glove_inventory(items, *, coin=None):
    from .mochi import ITEMS as MOCHI_ITEMS
    coin = COIN if coin is None else coin
    return (*items, coin, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 856, *BATTLE_ITEMS, PUNCHING_GLOVE)


def validate(project):
    rom = project.rom
    try:
        pointers = [rom.pointer(site + 1) for site, _, _ in SITES]
        installed_next86 = has_next86_stones(rom)
        if pointers == [source for _, source, _ in SITES]:
            return []
        coin = current_id(rom, COIN)
        from .native_mega_next86 import STONES
        variants = []
        for at, (_, _, items) in zip(pointers, SITES):
            from .mochi import ITEMS as MOCHI_ITEMS
            possible = [(*items, coin, 0), (*items, coin, *EVOLUTION_ITEMS, 0),
                        (*items, coin, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 0),
                        (*items, coin, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 856, 0),
                        (*items, coin, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 856, *BATTLE_ITEMS, 0),
                        (*_glove_inventory(items, coin=coin), 0),
                        (*_glove_inventory(items, coin=coin), *ADDITIONAL_BATTLE_ITEMS, 0)]
            matched = [(*possible[-1][:-1], *STONES, 0)] if installed_next86 else [
                values for values in possible
                if (at, at + len(values) * 2) in rom.allocations
                and rom.read(at, len(values) * 2) == struct.pack('<' + 'H' * len(values), *values)]
            if len(matched) != 1:
                raise RomError('Oldale mart inventory differs')
            variants.append(len(matched[0]) - len(items))
        if len(set(variants)) != 1:
            raise RomError('Oldale mart inventories disagree')
        battle_size = 2 + len(EVOLUTION_ITEMS) + len(MOCHI_ITEMS) + 1 + len(BATTLE_ITEMS)
        if variants[0] >= battle_size:
            _check_battle_items(project)
        if variants[0] >= battle_size + 1:
            _check_punching_glove(project)
        if variants[0] >= battle_size + 1 + len(ADDITIONAL_BATTLE_ITEMS):
            _check_additional_battle_items(project)
        item = project.adapter.get_record('items', coin)
        if item['name'].strip() != '索财灵的硬币' or item['price'] != PRICE:
            raise RomError('Coin identity or price differs')
        return []
    except (RomError, KeyError, IndexError, struct.error, ValueError, OSError) as exc:
        return [{'severity': 'error', 'message': 'Coin shop: ' + str(exc)}]


def _next86_inventory(coin):
    from .native_mega_next86 import STONES

    values = (*_glove_inventory(SITES[1][2], coin=coin), *ADDITIONAL_BATTLE_ITEMS, *STONES, 0)
    return struct.pack('<'+'H'*len(values), *values)


def _check_next86_checkout(rom, *, installed):
    for start, end in (CHECKOUT_DISPATCH, CHECKOUT_CODE):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('The native mart checkout code differs')
    start, end = CHECKOUT_BITMAP
    expected = bytearray(rom.source[start:end])
    if installed:
        for at, bits in NEXT86_CHECKOUT_BITS.items():
            expected[at - start] |= bits
    if rom.read(start, end - start) != expected:
        raise RomError('The native mart checkout permissions differ from the installed next86 inventory')


def allow_next86_checkout(rom):
    """Enable the five new stones in the native mart checkout bitmap."""
    from .native_mega_next86 import STONES

    # The stock routine indexes bytes backwards from the final bitmap byte.
    bits = {}
    for item in STONES:
        at = CHECKOUT_BITMAP[1] - 1 - (item >> 3)
        bits[at] = bits.get(at, 0) | (1 << (item & 7))
    if bits != NEXT86_CHECKOUT_BITS:
        raise RomError('Next86 stone IDs differ from the reviewed checkout bits')
    authorize(rom)
    _check_next86_checkout(rom, installed=False)
    with rom.transaction('Enable native mart checkout for five next86 Mega Stones'):
        for at, mask in bits.items():
            rom.write(at, bytes((rom.source[at] | mask,)))
        _check_next86_checkout(rom, installed=True)


def has_next86_stones(rom):
    first, second = (struct.unpack('<I', rom.read(site+1, 4))[0]-GBA_BASE
                     for site, _, _ in SITES)
    data = _next86_inventory(current_id(rom, COIN))
    from .native_terastal_items import ORB, _shop_inventory, recognized
    variants = (data, _shop_inventory(data)) if recognized(rom, ORB) else (data,)
    installed = first == second+2 and any(
        (second, second+len(data)) in rom.allocations and rom.read(second, len(data)) == data
        for data in variants)
    if installed or any(rom.read(at, 1) != rom.source[at:at + 1] for at in NEXT86_CHECKOUT_BITS):
        _check_next86_checkout(rom, installed=installed)
    return installed


def _check_inventory_incoming(rom, cell, start, end):
    # Releasing an inventory clears these bytes, so include unaligned
    # script pointers and all cartridge mirrors in the relocation check.
    for mirror in (GBA_BASE, 0x0A000000, 0x0C000000):
        for target in range(start, end):
            needle = struct.pack('<I', mirror + target)
            expected = cell if (mirror, target) == (GBA_BASE, start) else -1
            if (rom.data.find(needle) != expected
                    or expected >= 0 and rom.data.find(needle, expected + 1) >= 0):
                raise RomError('Oldale inventory has another incoming reference')


def add_next86_stones(project):
    from .dragonize import _allocate_best

    rom = project.rom
    coin = current_id(rom, COIN)
    old = []
    for site, _, items in SITES:
        at = rom.pointer(site+1)
        values = (*_glove_inventory(items, coin=coin), *ADDITIONAL_BATTLE_ITEMS, 0)
        data = struct.pack('<'+'H'*len(values), *values)
        end = at+len(data)
        if (at, end) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Next86 stones require the verified Oldale mart inventories')
        _check_inventory_incoming(rom, site+1, at, end)
        old.append((at, end))
    with rom.transaction('Offer the five Next86 Mega stones at Oldale mart'):
        data = _next86_inventory(coin)
        at = _allocate_best(rom, len(data), 0, len(rom.source))
        rom.write(at, data)
        rom.write_pointer(SITES[0][0]+1, at+2)
        rom.write_pointer(SITES[1][0]+1, at)
        for start, end in old:
            rom.release(start, end)
        allow_next86_checkout(rom)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.pointer(site + 1) != source for site, source, _ in SITES):
        raise RomError('Oldale mart inventory is already changed')
    if project.adapter.get_record('items', COIN)['name'].strip() != '索财灵的硬币':
        raise RomError('Coin item identity differs')
    with rom.transaction('Add Gimmighoul coins to Oldale mart'):
        for site, _, items in SITES:
            data = struct.pack('<' + 'H' * (len(items) + 2), *items, COIN, 0)
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(site + 1, at)
        project.adapter.update_record('items', COIN, {'price': PRICE})
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'item': COIN, 'price': PRICE, 'location': '古辰镇商店'}


def add_evolution_items(project):
    """Offer the already functional evolution items in the existing mart."""
    from .evolution_items import is_evolution_item

    rom = project.rom
    issues = validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    old = []
    for site, _, items in SITES:
        at = rom.pointer(site + 1)
        data = struct.pack('<' + 'H' * (len(items) + 2), *items, COIN, 0)
        if (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('The original coin inventory is required')
        old.append((at, at + len(data)))
    for ident, name in EVOLUTION_ITEMS.items():
        row = project.adapter.get_record('items', ident)
        if (row['name'].strip() != name or not 0 < row['price'] <= 9999
                or not is_evolution_item(rom, project.adapter, ident)):
            raise RomError('Evolution item identity, price or callback differs: ' + name)
    with rom.transaction('Offer existing evolution items at Oldale mart'):
        for (site, _, items), (start, end) in zip(SITES, old):
            values = (*items, COIN, *EVOLUTION_ITEMS, 0)
            data = struct.pack('<' + 'H' * len(values), *values)
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(site + 1, at)
            rom.release(start, end)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'items': EVOLUTION_ITEMS, 'location': '古辰镇商店'}


def _check_battle_items(project):
    from . import clear_amulet, covert_cloak, loaded_dice, fairy_feather
    for (ident, (name, price, effect)), module in zip(BATTLE_ITEMS.items(),
            (clear_amulet, covert_cloak, loaded_dice, fairy_feather)):
        row = project.adapter.get_record('items', ident)
        at = project.item_addition.offset + ident * 44
        if (row['name'].strip() != name or row['price'] != price or row['hold_effect'] != effect
                or project.rom.read(at + 26, 2) != b'\x01\x04' or not module.recognized(project.rom, ident)):
            raise RomError('Battle item identity, price, pocket or implementation differs: ' + name)


def add_battle_items(project):
    """Sell four existing held items through the original Oldale mart."""
    from .mochi import ITEMS as MOCHI_ITEMS

    rom = project.rom
    if validate(project):
        raise RomError('Oldale mart inventory must be intact')
    _check_battle_items(project)
    old = []
    for site, _, items in SITES:
        values = (*items, COIN, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 856, 0)
        data = struct.pack('<' + 'H' * len(values), *values)
        at = rom.pointer(site + 1)
        if (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Mochi and evolution item inventory is required')
        old.append((at, at + len(data)))
    with rom.transaction('Offer existing held items at Oldale mart'):
        for (site, _, items), (start, end) in zip(SITES, old):
            values = (*items, COIN, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 856, *BATTLE_ITEMS, 0)
            data = struct.pack('<' + 'H' * len(values), *values)
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(site + 1, at)
            rom.release(start, end)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'items': BATTLE_ITEMS, 'location': '古辰镇商店'}


def _check_punching_glove(project):
    from . import punching_glove
    row = project.adapter.get_record('items', PUNCHING_GLOVE)
    at = project.item_addition.offset + PUNCHING_GLOVE * 44
    if (row['name'].strip() != '拳击手套' or row['price'] != 15000
            or row['hold_effect'] != punching_glove.EFFECT or project.rom.read(at + 26, 2) != b'\x01\x04'
            or not punching_glove.recognized(project.rom, PUNCHING_GLOVE)
            or punching_glove.validate(project)):
        raise RomError('Punching Glove identity, price, pocket or implementation differs')


def add_punching_glove(project):
    """Offer the installed Punching Glove alongside the four held items."""
    from .mochi import ITEMS as MOCHI_ITEMS
    rom = project.rom
    if validate(project):
        raise RomError('Oldale mart inventory must be intact')
    _check_punching_glove(project)
    old = []
    for site, _, items in SITES:
        values = (*items, COIN, *EVOLUTION_ITEMS, *MOCHI_ITEMS, 856, *BATTLE_ITEMS, 0)
        data = struct.pack('<' + 'H' * len(values), *values)
        at = rom.pointer(site + 1)
        if (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Four held item inventory is required')
        old.append((at, at + len(data)))
    with rom.transaction('Offer Punching Glove at Oldale mart'):
        for (site, _, items), (start, end) in zip(SITES, old):
            values = (*_glove_inventory(items), 0)
            data = struct.pack('<' + 'H' * len(values), *values)
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(site + 1, at)
            rom.release(start, end)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'item': PUNCHING_GLOVE, 'price': 15000, 'location': '古辰镇商店'}


def _check_additional_battle_items(project):
    from . import ability_shield, native_stat_copy
    for ident, module in ((ability_shield.ITEM, ability_shield), (native_stat_copy.ITEM, native_stat_copy)):
        name, price, effect = ADDITIONAL_BATTLE_ITEMS[ident]
        row = project.adapter.get_record('items', ident)
        at = project.item_addition.offset + ident * 44
        if (row['name'].strip() != name or row['price'] != price or row['hold_effect'] != effect
                or project.rom.read(at + 26, 2) != b'\x01\x04' or not module.recognized(project.rom, ident)):
            raise RomError('Additional battle item identity, price, pocket or implementation differs: ' + name)


def add_additional_battle_items(project):
    """Offer Ability Shield and Mirror Herb through both existing inventories."""
    rom = project.rom
    authorize(rom)
    issues = validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    _check_additional_battle_items(project)
    inventories = []
    for site, _, items in SITES:
        previous = _glove_inventory(items)
        cell = site + 1
        start = rom.pointer(cell)
        end = start + 2 * (len(previous) + 1)
        old = struct.pack('<' + 'H' * (len(previous) + 1), *previous, 0)
        if (start, end) not in rom.allocations or rom.read(start, len(old)) != old:
            raise RomError('Five held item inventory is required')
        _check_inventory_incoming(rom, cell, start, end)
        values = (*previous, *ADDITIONAL_BATTLE_ITEMS, 0)
        inventories.append((cell, start, end, struct.pack('<' + 'H' * len(values), *values)))
    with rom.transaction('Offer Ability Shield and Mirror Herb at Oldale mart'):
        for cell, start, end, data in inventories:
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(cell, at)
            rom.release(start, end)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'items': {ident: price for ident, (_, price, _) in ADDITIONAL_BATTLE_ITEMS.items()},
            'location': '古辰镇商店'}


def relocate_first_inventory(project):
    """Move the extended first inventory, preserving its contents and ownership."""
    rom = project.rom
    issues = validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    site, _, items = SITES[0]
    values = (*items, COIN, *EVOLUTION_ITEMS, 0)
    data = struct.pack('<' + 'H' * len(values), *values)
    old = rom.pointer(site + 1)
    if (old, old + len(data)) not in rom.allocations or rom.read(old, len(data)) != data:
        raise RomError('The extended first inventory is required')
    with rom.transaction('Relocate Oldale first inventory'):
        new = rom.allocate(len(data), 4)
        rom.write(new, data)
        rom.write_pointer(site + 1, new)
        rom.release(old, old + len(data))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return new
