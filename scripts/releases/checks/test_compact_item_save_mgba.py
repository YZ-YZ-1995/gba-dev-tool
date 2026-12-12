"""Save a disposable legacy game and migrate it through mGBA's title and Save menus."""

from collections import Counter, defaultdict
from ctypes import string_at

import struct

from gba_tool import native_compact_item_save as runtime

FLASH_SIZE, SECTOR_SIZE, SECTOR_SIGNATURE = 0x20000, 0x1000, 0x08012025


def flash_bytes(game):
    pointer = game.core.retro_get_memory_data(0)
    assert pointer and game.core.retro_get_memory_size(0) == FLASH_SIZE
    return string_at(pointer, FLASH_SIZE)


def latest_complete(flash):
    groups = defaultdict(dict)
    for physical in range(28):
        start = physical * SECTOR_SIZE
        sector = flash[start:start + SECTOR_SIZE]
        logical, _, signature, counter = struct.unpack_from('<HHII', sector, runtime.LOGICAL)
        if signature == SECTOR_SIGNATURE and logical < 14:
            groups[(counter, physical // 14)][logical] = struct.unpack_from('<I', sector, runtime.DATA_END)[0]
    counter, slot = max(key for key, rows in groups.items() if len(rows) == 14)
    return counter, slot, groups[counter, slot]


def inventory(game):
    key = struct.unpack('<H', game.read(game.word(runtime.SB2) + 0xAC, 2))[0]
    totals = Counter()
    for address, offset, count, _, kind in runtime.RANGES:
        if kind == runtime.BAG:
            data = game.read(address + offset, count * 4)
            for item, quantity in struct.iter_unpack('<HH', data):
                if item:
                    totals[item] += quantity ^ key
    return dict(sorted(totals.items()))
