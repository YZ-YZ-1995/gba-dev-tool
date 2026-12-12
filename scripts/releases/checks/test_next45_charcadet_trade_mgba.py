"""Exercise the native material battles, both armor trades and cold Flash."""

import struct

from test_next41_tandemaus_mgba import BAG_ITEMS
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2
from test_native_mega_feraligatr_mgba import halfword


def amount(game, item):
    key = halfword(game, game.word(SAVE_2) + KEY_OFFSET)
    starts = game.word(BAG_ITEMS)
    size = game.read(BAG_ITEMS + 4, 1)[0] * 4
    return sum(price ^ key for kind, price in struct.iter_unpack('<HH', game.read(starts, size)) if kind == item)
