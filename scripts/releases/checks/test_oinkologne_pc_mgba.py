"""Verify distinct PC box icons and box scrolling in the real native menu."""

import struct

from test_next42_kubfu_mgba import CONFIRM, NORTH, idle, position, pulse

from test_next38_dudunsparce_art_mgba import read_display
from test_ogerpon_mask_summary_mgba import MAIN

PC_MAIN, STORAGE_PTR = 0x080C7D55, 0x03005D94
BOX_SLOTS, BOX_SIZE = 30, 80
APPROACH = (10, 2, 2, 2)


def open_pc(game, *, mode=0):
    x, y, group, number = APPROACH
    game.inject_script(b'\x39' + struct.pack('<BBBHH', group, number, 255, x, y) + b'\x02')
    game.run(240)
    assert position(game) == APPROACH and idle(game)
    pulse(game, NORTH, 25)
    for _ in range(5):
        pulse(game, CONFIRM, 85)
    for _ in range(mode):
        pulse(game, 5, 25)
    pulse(game, CONFIRM, 180 if mode else 85)
    assert game.word(MAIN) == PC_MAIN, hex(game.word(MAIN))
