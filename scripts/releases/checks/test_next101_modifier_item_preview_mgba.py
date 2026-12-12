"""Check the modifier's native item-preview tiles and colors in mGBA."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.resources import _decode_lz77
from research_ue56_warp import Session, rgb_frame
from test_item_icons_ui_mgba import icon_pair, record
from test_milk_drink_mgba import seed_ram
from test_next38_dudunsparce_art_mgba import read_display
from test_ogerpon_mask_summary_mgba import MAIN
from test_v551_modifier_mgba import CONFIRM, EDITOR, RIGHT, SOUTH, STATE, gift, open_from_item, press

ITEMS = (13, *range(0x359, 0x360))
CURRENT_ITEM, ITEM_ROWS = 0x02021EF0, 0x02021F04
ICON_X, ICON_Y = 104, 32


def open_item_list(game):
    game.restore(STATE.read_bytes())
    game.run(4)
    gift(game, 25, 25)
    open_from_item(game)
    game.run(120)
    press(game, RIGHT, CONFIRM, CONFIRM, SOUTH)
    assert game.word(MAIN) == EDITOR
    return game.state()


def selected_item(game, state, item):
    game.restore(state)
    # Start the native list two steps before the target instead of paging hundreds of rows.
    seed_ram(game, ITEM_ROWS, struct.pack('<7H', *range(item - 3, item + 4)))
    press(game, SOUTH, SOUTH)
    assert struct.unpack('<H', game.read(CURRENT_ITEM, 2))[0] == item


def display_matches(game, payload, item):
    tiles_at, palette_at = icon_pair(payload, item)
    tiles, _ = _decode_lz77(payload[tiles_at:tiles_at+1024], 288, allow_overrun=True)
    palette, _ = _decode_lz77(payload[palette_at:palette_at+1024], 32, allow_overrun=True)
    oam = read_display(game, 0x07000000)
    attr, = (a2 for a0, a1, a2, _ in struct.iter_unpack('<4H', oam)
             if a0 == ICON_Y and a1 == (0x8000 | ICON_X))
    tile = 0x10000 + (attr & 0x3FF) * 32
    color = 0x200 + (attr >> 12) * 32
    vram = read_display(game, 0x06000000)
    palettes = read_display(game, 0x05000000)
    bitmap = b''.join(tiles[row:row+96] + bytes(32) for row in range(0, 288, 96)) + bytes(128)
    assert vram[tile:tile+len(bitmap)] == bitmap, ('item tile mismatch', item)
    assert palettes[color:color+32] == palette, ('item palette mismatch', item)

    raw, width, height, pitch, fmt = game.last
    rgb = rgb_frame(raw, width, height, pitch, fmt)
    opaque = 0
    for y in range(24):
        # Long names in the list can cover the left edge of the preview.
        for x in range(8, 24):
            index = (y // 8 * 3 + x // 8) * 32 + y % 8 * 4 + x % 8 // 2
            pixel = tiles[index] >> (x % 2 * 4) & 15
            if not pixel:
                continue
            color, = struct.unpack_from('<H', palette, pixel * 2)
            expected = tuple((color >> shift & 31) * 255 // 31 for shift in (0, 5, 10))
            at = ((y + ICON_Y) * width + x + ICON_X) * 3
            assert max(abs(a-b) for a, b in zip(rgb[at:at+3], expected, strict=True)) <= 5, (item, x, y)
            opaque += 1
    assert opaque
    return {'id': item, 'name': record(payload, item)[0], 'opaque_pixels': opaque}


def verify(image, digest, *, screenshots=None):
    payload = Path(image).read_bytes()
    assert sha256(payload).hexdigest() == digest
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ue55-modifier-item-preview-') as temporary:
        directory = Path(temporary)
        path = directory / 'modifier.gba'
        path.write_bytes(payload)
        game = Session(path, directory)
        try:
            state = open_item_list(game)
            cases = []
            for item in ITEMS:
                selected_item(game, state, item)
                cases.append(display_matches(game, payload, item))
                if screenshots is not None and item == 0x35C:
                    game.screenshot(screenshots / 'modifier-item-35c.png')
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro',
            'cases': cases, 'user_save_used': False}
