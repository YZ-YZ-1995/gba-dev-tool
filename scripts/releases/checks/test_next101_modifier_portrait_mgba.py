"""Check the real modifier's OBJ tiles and palettes against next101's art."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.resources import _decode_lz77
from research_ue56_warp import Session
from test_next38_dudunsparce_art_mgba import read_display
from test_v551_modifier_mgba import CONFIRM, STATE, gift, open_from_item, press

R = 11
CASES = ((25, 'pikachu'), (1212, 'tarountula'), (1272, 'tatsugiri'),
         (1288, 'iron-moth'), (1313, 'hydrapple'))


def _word(rom, offset):
    return struct.unpack_from('<I', rom, offset)[0]


def _asset_at(rom, table, species, stride):
    at = _word(rom, table) - 0x08000000
    return _word(rom, at + species * stride)


def _decode(rom, pointer, maximum):
    return _decode_lz77(rom[(pointer - 0x08000000) & 0x1FFFFFF:], maximum, allow_overrun=True)[0]


def rendered_case(game, rom, species, screenshots=None, label=None):
    game.restore(STATE.read_bytes())
    game.run(4)
    gift(game, species, 25)
    open_from_item(game)
    game.run(120)
    press(game, CONFIRM, R, R, R, R, R)
    menu = game.read(0x02021EC4, 0x39)
    assert menu[0] == 0x15
    assert struct.unpack_from('<H', menu, 0x12)[0] == species
    assert struct.unpack_from('<H', menu, 0x2C)[0] == species

    icon_ptr = _asset_at(rom, 0x138, species, 4)
    if icon_ptr >> 25 == 6:
        expected_icon = _decode(rom, icon_ptr, 512) * 2
    else:
        at = (icon_ptr - 0x08000000) & 0x1FFFFFF
        expected_icon = rom[at:at + 1024]
    expected_portrait = _decode(rom, _asset_at(rom, 0x128, species, 8), 8192)[:2048]
    expected_palette = _decode(rom, _asset_at(rom, 0x130 + 4 * menu[0x38], species, 8), 32)
    icon_slot = rom[(_word(rom, 0x13C) - 0x08000000) + species]
    icon_palette_at = _word(rom, 0x57C540 + 8 * icon_slot) - 0x08000000
    expected_icon_palette = rom[icon_palette_at:icon_palette_at + 32]

    tiles = read_display(game, 0x06000000)[0x10000:]
    colors = read_display(game, 0x05000000)[0x200:]
    oam = tuple(struct.iter_unpack('<4H', read_display(game, 0x07000000)))
    header = next(row for row in oam if not row[0] & 0x0200 and row[1] >> 14 == 2
                  and (row[2] & 0x03FF) in (32, 48))
    portrait = next(row for row in oam if not row[0] & 0x0200 and row[1] >> 14 == 3
                    and row[2] & 0x03FF == 96)
    assert tiles[0x400:0x800] == expected_icon, species
    assert tiles[0xC00:0x1400] == expected_portrait, species
    assert header[2] >> 12 == icon_slot + 1
    assert colors[32 * (icon_slot + 1):32 * (icon_slot + 2)] == expected_icon_palette, species
    assert colors[32 * (portrait[2] >> 12):32 * ((portrait[2] >> 12) + 1)] == expected_palette, species
    if screenshots is not None:
        game.screenshot(screenshots / f'modifier-portrait-{label}.png')
    return {'species': species, 'icon_palette': icon_slot, 'compressed_icon': icon_ptr >> 25 == 6,
            'icon_bytes': len(expected_icon), 'portrait_bytes': len(expected_portrait)}


def verify(image, digest, *, screenshots=None):
    rom = Path(image).read_bytes()
    assert sha256(rom).hexdigest() == digest
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ue55-modifier-portraits-') as temp:
        directory = Path(temp)
        path = directory / 'modifier.gba'
        path.write_bytes(rom)
        game = Session(path, directory)
        try:
            cases = {label: rendered_case(game, rom, species, screenshots, label) for species, label in CASES}
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro',
            'cases': cases, 'user_save_used': False}
