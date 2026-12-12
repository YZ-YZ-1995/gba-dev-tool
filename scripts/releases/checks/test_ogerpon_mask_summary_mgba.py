"""Check ordinary Ogerpon mask portraits using the native party summary menus."""

import struct

from test_next38_dudunsparce_art_mgba import read_display

START, A, B, DOWN = 3, 8, 0, 5
MAIN, PARTY_SCREEN, SUMMARY_SCREEN = 0x030022C4, 0x081B01B1, 0x081BFAB5


def key(game, button):
    game.run(5, (button,))
    game.run(100)


def open_summary(game):
    game.inject_script(b'\x29\x60\x08\x02')
    game.run(3)
    key(game, START)
    key(game, A)
    assert game.word(MAIN) == PARTY_SCREEN
    key(game, A)
    key(game, A)
    assert game.word(MAIN) == SUMMARY_SCREEN


def visible(game, data, shiny):
    sprite, _, normal, alternate = data
    palette = alternate if shiny else normal
    for _ in range(24):
        oam = read_display(game, 0x07000000)
        pixels = read_display(game, 0x06000000)[0x10000:]
        colors = read_display(game, 0x05000000)[0x200:]
        for obj, (a0, a1, a2, _) in enumerate(struct.iter_unpack('<4H', oam)):
            if a0 & 0xE200 or a1 >> 14 != 3 or (a1 & 511, a0 & 255) != (8, 32):
                continue
            tile = (a2 & 1023) * 32
            color = (a2 >> 12) * 32
            if pixels[tile:tile + 2048] == sprite[:2048] and colors[color:color + 32] == palette:
                return {'oam': obj, 'origin': [8, 32], 'tile_bytes': 2048, 'palette_bytes': 32}
        game.run(4)
    raise AssertionError('The visible summary sprite or palette differs from the expected mask')
