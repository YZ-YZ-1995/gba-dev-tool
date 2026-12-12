"""Buy, find, learn, and reload the four native DLC evolution locations."""

from test_next42_kubfu_mgba import SAVE_1
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2
from test_next45_charcadet_trade_mgba import amount


def inject(game, payload, frames=25):
    game.inject_script(payload + b'\x02')
    game.run(frames)


def money(game):
    return game.word(game.word(SAVE_1) + 0x490) ^ game.word(game.word(SAVE_2) + KEY_OFFSET)
