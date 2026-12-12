"""Exercise Color Change after ordinary and Stellar Tera Blast in mGBA."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.native_mega_feraligatr import ABILITIES
from research_ue56_warp import Session
from test_milk_drink_mgba import halfword, seed_ram
from test_native_mega_feraligatr_mgba import choosing, pulse
from test_next36_mega_mgba import CONFIRM, TOGGLE_MEGA, await_frames, open_move_menu
from test_next90_terastal_battle_mgba import FIRE, STELLAR, TARGET, _begin


def verify(image, digest):
    assert sha256(image.read_bytes()).hexdigest() == digest
    results = {}
    with TemporaryDirectory(prefix='next93-color-change-') as folder:
        game = Session(image, Path(folder))
        try:
            for label, assigned, expected in (('ordinary', FIRE, b'\x0a\x0a'), ('stellar', STELLAR, b'\0\0')):
                _begin(game, assigned, 143)
                seed_ram(game, ABILITIES + 2, struct.pack('<H', 16))
                assert game.read(TARGET + 0x21, 2) == b'\0\0'
                before = halfword(game, TARGET + 0x28)
                open_move_menu(game)
                pulse(game, TOGGLE_MEGA, 35)
                pulse(game, CONFIRM, 20)
                await_frames(game, lambda: halfword(game, TARGET + 0x28) < before, 2400,
                             'Tera Blast dealt damage', advance=True)
                await_frames(game, lambda: choosing(game), 2300, 'Color Change complete', advance=True)
                actual = game.read(TARGET + 0x21, 2)
                assert actual == expected, (label, list(actual), list(expected))
                results[label] = {'damage': before - halfword(game, TARGET + 0x28), 'types': list(actual)}
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA', 'color_change': results}
