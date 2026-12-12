"""Verify the two Oldale counters, DLC stall and item descriptions in mGBA."""

from test_item_icons_ui_mgba import MAIN_CALLBACK, MART, SITES, pointer, setup

from gba_tool.adapters import decode_text
from gba_tool.item_addition import ITEM_STRIDE, TABLE_REFERENCES
from research_ue56_warp import SCRIPT
from test_next42_kubfu_mgba import CONFIRM, flag, pulse

OLDALE = (2, 4)
APPROACH = (1, 5)
DEX_FLAG = 0x74


def _description(data, item):
    table = pointer(data, TABLE_REFERENCES[1])
    start = pointer(data, table + ITEM_STRIDE * item + 20)
    end = data.index(0xFF, start, start + 64)
    return decode_text(data[start:end])


def _open_buy(game):
    for _ in range(8):
        pulse(game, CONFIRM, 70)
        if game.word(MAIN_CALLBACK) == MART:
            return
    raise AssertionError('Shop interaction did not reach the native purchase window')
