"""Check typing through rendered native summary icons, including party navigation."""

from hashlib import sha256

import struct

from test_next38_dudunsparce_art_mgba import read_display

LEFT, RIGHT, UP = (120, 48), (160, 48), 4


def icons(game):
    control = struct.unpack_from('<H', read_display(game, 0x04000000))[0]
    assert control & 0x10C0 == 0x1040, hex(control)
    oam = read_display(game, 0x07000000)
    tiles = read_display(game, 0x06000000)[0x10000:]
    palettes = read_display(game, 0x05000000)[0x200:]
    icons_by_position = {}
    for a0, a1, a2, _ in struct.iter_unpack('<4H', oam):
        position = (a1 & 511, a0 & 255)
        if (position not in (LEFT, RIGHT)
                or a0 & 0xFF00 != 0x4000 or a1 & 0xFE00 != 0x8000):
            continue
        assert position not in icons_by_position
        tile, palette = (a2 & 1023) * 32, (a2 >> 12) * 32
        pixels, colors = tiles[tile:tile + 256], palettes[palette:palette + 32]
        assert len(pixels) == 256 and len(colors) == 32 and any(pixels)
        icons_by_position[position] = sha256(pixels + colors).hexdigest()
    assert LEFT in icons_by_position
    return [icons_by_position[p] for p in (LEFT, RIGHT) if p in icons_by_position]
