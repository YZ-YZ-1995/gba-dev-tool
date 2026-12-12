"""Compare selected item icons on native bag and purchase screens in mGBA."""

from hashlib import sha256

import struct

from gba_tool.adapters import decode_text
from gba_tool.coin_shop import SITES
from gba_tool.item_addition import ICON_REFERENCES, ITEM_STRIDE, TABLE_REFERENCES
from gba_tool.resources import _decode_lz77
from gba_tool.rom import GBA_BASE
from research_ue56_warp import Session, rgb_frame
from test_next36_mega_mgba import STATE, pulse
from test_next42_kubfu_mgba import CONFIRM, RIGHT, START, idle
from test_next50_dlc_evolution_sites_mgba import inject
from verify_startup_notice import mapped_read

STATE_SHA256 = '2ade168cc1a49d76feec6617c20d270b0e345ab1132f1550c2799a02d4100401'
MAIN_CALLBACK = 0x030022C4
BAG, MART = 0x081AAD5D, 0x080DFD65

ICON_X, ICON_Y = 8, 72


def u16(data, at):
    return struct.unpack_from('<H', data, at)[0]


def pointer(data, at):
    value = struct.unpack_from('<I', data, at)[0]
    assert GBA_BASE <= value < GBA_BASE + len(data)
    return value - GBA_BASE


def icon_pair(data, item):
    table = pointer(data, ICON_REFERENCES[0])
    assert pointer(data, ICON_REFERENCES[1]) == table
    return tuple(pointer(data, table + item * 8 + offset) for offset in (0, 4))


def record(data, item):
    at = pointer(data, TABLE_REFERENCES[1]) + item * ITEM_STRIDE
    assert u16(data, at + 14) == item
    return decode_text(data[at:at + 14]).strip(), data[at + 26]


def assert_displayed(game, item, callback):
    assert game.word(MAIN_CALLBACK) == callback
    graphics, colours = icon_pair(game.payload, item)
    tiles, _ = _decode_lz77(game.payload[graphics:graphics + 1024], 288, allow_overrun=True)
    palette, _ = _decode_lz77(game.payload[colours:colours + 1024], 32, allow_overrun=True)
    assert len(tiles) == 288 and len(palette) == 32

    oam = mapped_read(game, 0x07000000, 0x400)
    attr, = (attr2 for attr0, attr1, attr2, _ in struct.iter_unpack('<4H', oam)
             if attr0 == ICON_Y and attr1 == 0x8000 | ICON_X)
    tile_start = 0x06010000 + (attr & 0x3FF) * 32
    palette_start = 0x05000200 + (attr >> 12) * 32
    displayed = b''.join(mapped_read(game, tile_start + row * 128, 96) for row in range(3))
    assert displayed == tiles and mapped_read(game, palette_start, 32) == palette

    raw, width, height, pitch, pixel_format = game.last
    assert (width, height) == (240, 160)
    screen = rgb_frame(raw, width, height, pitch, pixel_format)
    visible, greatest_delta = bytearray(), 0
    for y in range(24):
        for x in range(24):
            tile = (y // 8 * 3 + x // 8) * 32
            pixel = tiles[tile + y % 8 * 4 + x % 8 // 2] >> (x % 2 * 4) & 15
            if pixel == 0:
                continue
            color = u16(palette, pixel * 2)
            expected = [(color >> shift & 31) * 255 // 31 for shift in (0, 5, 10)]
            at = ((y + ICON_Y) * width + x + ICON_X) * 3
            observed = screen[at:at + 3]
            greatest_delta = max(greatest_delta, *(abs(a - b) for a, b in zip(expected, observed)))
            visible.extend(observed)
    # The core converts BGR555 to RGB565, which can quantize green by up to 5.
    assert visible and greatest_delta <= 5, (item, callback, greatest_delta)
    return {'id': item, 'name': record(game.payload, item)[0], 'icon_graphics': graphics,
            'icon_palette': colours, 'decoded_tiles_sha256': sha256(tiles).hexdigest(),
            'displayed_rgb_sha256': sha256(visible).hexdigest(),
            'opaque_pixels_verified': len(visible) // 3, 'max_rgb_delta': greatest_delta}


def setup(game, fixture):
    game.restore(fixture)
    game.frame = 0
    game.run(3)
    assert idle(game)


def bag_icon(game, fixture, item):
    setup(game, fixture)
    inject(game, struct.pack('<BHH', 0x44, item, 1))
    pulse(game, START, 42)
    pulse(game, CONFIRM, 80)
    pocket = record(game.payload, item)[1]
    assert pocket in (1, 4), (item, pocket)
    for _ in range(pocket - 1):
        pulse(game, RIGHT, 36)
    return assert_displayed(game, item, BAG)
