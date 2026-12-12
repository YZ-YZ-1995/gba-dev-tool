"""Use the donor's actual in-game editor on an isolated mGBA fixture."""

import struct

from test_next36_mega_mgba import STATE, gift
from test_next42_kubfu_mgba import CONFIRM, RIGHT, SOUTH, START, pulse
from test_next41_tandemaus_mgba import BAG_ITEMS
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2
from test_next50_dlc_evolution_sites_mgba import inject

LEFT, CANCEL = 6, 0
KEY_ITEM, MASTER_BALL = 72, 1
EDITOR, FIELD = 0x09F7C9D5, 0x08085E5D


def press(game, *buttons):
    for button in buttons:
        pulse(game, button, 120)


def bag(game):
    key, = struct.unpack('<H', game.read(game.word(SAVE_2) + KEY_OFFSET, 2))
    result = {}
    for pocket in range(5):
        at = BAG_ITEMS + 8 * pocket
        size = game.read(at + 4, 1)[0] * 4
        for item, quantity in struct.iter_unpack('<HH', game.read(game.word(at), size)):
            if item:
                result[item] = result.get(item, 0) + (quantity ^ key)
    return result


def open_from_item(game):
    inject(game, struct.pack('<BHH', 0x44, KEY_ITEM, 1))
    assert bag(game)[KEY_ITEM] == 1
    press(game, START, CONFIRM, LEFT, SOUTH, CONFIRM, CONFIRM)
