"""Verify the move menu's crystal sprites and stock gimmick art on mGBA."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next92 import BASE, ORIGINAL
from gba_tool import native_terastal_selection as selection
from gba_tool.resources import decode_4bpp_tiles
from research_ue56_warp import Session, rgb_frame
from test_next38_dudunsparce_art_mgba import read_display
from test_next90_terastal_selection_mgba import (
    A, CHOOSE_MOVE, DYNAMAX_BAND, MEGA_KEY, PLAYER_CONTROLLER, SELECT, STATE, Z_RING, battle, modes, pulse,
)

B = 0
SPRITES = 0x02020630
STOCK_CASES = (
    ('mega', 160, 697, 11, MEGA_KEY, 4),
    ('z_move', 25, 623, 11, Z_RING, 1),
    ('dynamax', 25, 0, 0, DYNAMAX_BAND, 3),
)


def icon(game):
    gimmicks = game.word(selection.GIMMICKS)
    sprite_id = (struct.unpack('<H', game.read(gimmicks + 2, 2))[0] >> 6) & 63
    attrs = struct.unpack('<3H', game.read(SPRITES + 68 * sprite_id, 6))
    attr0, attr1, attr2 = attrs
    assert not attr0 & 0x200 and attr1 & 511 < 240 and attr0 & 255 < 160, (sprite_id, attrs)
    assert any(row[:3] == attrs for row in struct.iter_unpack('<4H', read_display(game, 0x07000000))), attrs
    tile_base, palette_base = (attr2 & 1023) * 32, 0x200 + (attr2 >> 12) * 32
    tiles = read_display(game, 0x06000000)[0x10000 + tile_base:0x10200 + tile_base]
    colors = read_display(game, 0x05000000)[palette_base:palette_base + 32]
    return attrs, tiles, colors


def rendered_pixels(game, attrs, tiles):
    x, y = attrs[1] & 511, attrs[0] & 255
    assert attrs[0] & 0xE300 == 0 and attrs[1] >> 14 == 2 and x + 32 <= 240 and y + 32 <= 160
    screen = rgb_frame(*game.last)
    matches = opaque = 0
    for row, indices in enumerate(decode_4bpp_tiles(tiles, 32, 32)):
        for col, color in enumerate(indices):
            if color:
                opaque += 1
                pos = 3 * ((y + row) * 240 + x + col)
                matches += all(abs(actual - expected * 255 // 31) <= 5
                               for actual, expected in zip(screen[pos:pos + 3], selection.CRYSTAL_COLORS[color]))
    assert opaque and matches >= opaque * 0.90, (matches, opaque)
    return matches


def stock_art(game, fixture):
    results = {}
    for name, species, held, encoded, key, mode in STOCK_CASES:
        battle(game, fixture, species, held, encoded, key)
        before = icon(game)[1:]
        pulse(game, SELECT)
        assert modes(game) == mode, name
        results[name] = before, icon(game)[1:]
    return results


def verify(image, digest):
    assert sha256(image.read_bytes()).hexdigest() == digest
    assert sha256(ORIGINAL.read_bytes()).hexdigest() == BASE
    fixture = STATE.read_bytes()
    with TemporaryDirectory(prefix='next92-move-menu-icons-') as directory:
        folder = Path(directory)
        base = Session(ORIGINAL, folder)
        try:
            stock = stock_art(base, fixture)
        finally:
            base.close()
        game = Session(image, folder)
        try:
            assert stock_art(game, fixture) == stock
            crystals = {}
            palette = struct.pack('<16H', *(r | g << 5 | b << 10 for r, g, b in selection.CRYSTAL_COLORS))
            for name, encoded in (('terastal', 11), ('stellar', selection.STELLAR)):
                battle(game, fixture, 25, 0, encoded, 0)
                frames = selection._crystal_frames(encoded == selection.STELLAR)
                assert modes(game) == 0
                idle, idle_tiles, idle_palette = icon(game)
                assert (idle_tiles, idle_palette) == (frames[:512], palette), name
                assert all(idle_tiles != frame and idle_palette != colors for frame, colors in stock['mega']), name
                idle_pixels = rendered_pixels(game, idle, idle_tiles)

                pulse(game, SELECT)
                assert modes(game) == selection.SELECT_TERA, name
                selected, selected_tiles, selected_palette = icon(game)
                assert (selected_tiles, selected_palette) == (frames[512:], palette), name
                active_pixels = rendered_pixels(game, selected, selected_tiles)

                pulse(game, B)
                assert game.word(PLAYER_CONTROLLER) == CHOOSE_MOVE and modes(game) == 0, name
                assert icon(game)[1:] == (idle_tiles, palette), name
                pulse(game, B)
                assert game.word(PLAYER_CONTROLLER) != CHOOSE_MOVE
                pulse(game, A)
                game.run(30)
                assert game.word(PLAYER_CONTROLLER) == CHOOSE_MOVE and modes(game) == 0, name
                assert icon(game)[1:] == (idle_tiles, palette), name
                crystals[name] = {'idle_tiles_sha256': sha256(idle_tiles).hexdigest(),
                                  'selected_tiles_sha256': sha256(selected_tiles).hexdigest(),
                                  'idle_visible_pixels': idle_pixels, 'selected_visible_pixels': active_pixels}
            assert crystals['terastal']['idle_tiles_sha256'] != crystals['stellar']['idle_tiles_sha256']
        finally:
            game.close()
    return {'icons': crystals, 'stock_icons_unchanged': list(stock), 'cancel_and_reopen': True,
            'user_save_used': False}
