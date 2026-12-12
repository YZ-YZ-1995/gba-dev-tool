"""Exercise three-digit quantities in the native Bag and shop in mGBA."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import ctypes
import struct

from build_next91 import ROM_NAME, ROOT as NEXT91
from gba_tool.native_bag_quantity import AFTER, BEFORE, SITES
from research_ue56_warp import SCRIPT, Session, rgb_frame
from test_item_icons_ui_mgba import BAG, MAIN_CALLBACK, STATE, STATE_SHA256, record, setup
from test_next42_kubfu_mgba import CONFIRM, RIGHT, SOUTH, START, pulse
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2

BASE_SHA256 = '90139402cf83b302e5d35275993a858b341056a202a7195f3a498ed58f7627a9'
BAG_POCKETS, TEXT = 0x02039DD8, 0x02021FC4
POTION, MEGA_RING, BERRY, FIRE_SHARD, PSYCHIC_SHARD = 13, 120, 133, 816, 825
COUNT = (202, 18, 231, 32)
DIGITS = (221, 18, 231, 32)
NAME = (107, 18, 202, 32)
SELL_COUNT = (141, 91, 172, 103)


def _crop(game, box):
    pixels, width, height, pitch, fmt = game.last
    screen = rgb_frame(pixels, width, height, pitch, fmt)
    x0, y0, x1, y1 = box
    return b''.join(screen[(width * row + x0) * 3:(width * row + x1) * 3]
                    for row in range(y0, y1))


def _text(game):
    return game.read(TEXT, 12).split(b'\xff', 1)[0].hex()


def _open(game, fixture, item, quantity, *, selling=False):
    setup(game, fixture)
    _, pocket = record(game.payload, item)
    descriptor = BAG_POCKETS + (pocket - 1) * 8
    address, slots = struct.unpack('<IB3x', game.read(descriptor, 8))
    key, = struct.unpack('<H', game.read(game.word(SAVE_2) + KEY_OFFSET, 2))
    # The collection can contain one saved stack above the ordinary pickup cap.
    entry = struct.pack('<HH', item, quantity ^ key)
    pocket_data = entry + struct.pack('<HH', 0, key) * (slots - 1)
    ctypes.memmove(game.locate(address, len(pocket_data)), pocket_data, len(pocket_data))
    if selling:
        inventory = struct.pack('<HH', POTION, 0)
        game.inject_script(b'\x86' + struct.pack('<I', SCRIPT + 6) + b'\x02' + inventory + b'\x02')
        game.run(240)
        pulse(game, SOUTH, 90)
    else:
        pulse(game, START, 42)
    pulse(game, CONFIRM, 90)
    for _ in range(pocket - 1):
        pulse(game, RIGHT, 36)
    assert game.word(MAIN_CALLBACK) == BAG


def _run(image, fixture):
    with TemporaryDirectory(prefix='next92-bag-quantity-') as folder:
        game = Session(image, Path(folder))
        try:
            rows = {}
            for item, quantity in ((FIRE_SHARD, 1), (FIRE_SHARD, 99), (FIRE_SHARD, 100),
                                   (FIRE_SHARD, 999), (PSYCHIC_SHARD, 999), (BERRY, 100),
                                   (BERRY, 999), (MEGA_RING, 1)):
                _open(game, fixture, item, quantity)
                rows[item, quantity] = {
                    'text': _text(game), 'count': _crop(game, COUNT),
                    'digits': _crop(game, DIGITS), 'name': _crop(game, NAME),
                }

            _open(game, fixture, POTION, 100)
            for button in (CONFIRM, SOUTH, CONFIRM, SOUTH):
                pulse(game, button, 90)
            toss = _text(game)

            sell = {}
            for item in (POTION, BERRY):
                _open(game, fixture, item, 100, selling=True)
                for button in (CONFIRM, SOUTH):
                    pulse(game, button, 90)
                sell[item] = _crop(game, SELL_COUNT)
            return rows, toss, sell
        finally:
            game.close()


def verify(image, digest):
    baseline = NEXT91 / ROM_NAME
    for path, expected_sha, instruction in ((baseline, BASE_SHA256, BEFORE), (image, digest, AFTER)):
        payload = path.read_bytes()
        assert sha256(payload).hexdigest() == expected_sha
        assert all(payload[site:site + 2] == instruction for site in SITES)
    fixture = STATE.read_bytes()
    assert sha256(fixture).hexdigest() == STATE_SHA256
    old, old_toss, old_sell = _run(baseline, fixture)
    new, new_toss, new_sell = _run(image, fixture)

    assert [old[FIRE_SHARD, qty]['text'] for qty in (1, 99, 100, 999)] == [
        'b977a2', 'b9aaaa', 'b9aca1', 'b9acaa',
    ]
    assert [new[FIRE_SHARD, qty]['text'] for qty in (1, 99, 100, 999)] == [
        'b97777a2', 'b977aaaa', 'b9a2a1a1', 'b9aaaaaa',
    ]
    for qty in (1, 99):
        assert old[FIRE_SHARD, qty]['digits'] == new[FIRE_SHARD, qty]['digits']
    for qty in (100, 999):
        assert old[BERRY, qty] == new[BERRY, qty]
        assert new[FIRE_SHARD, qty]['count'] == old[BERRY, qty]['count']
    assert old[PSYCHIC_SHARD, 999]['name'] == new[PSYCHIC_SHARD, 999]['name']
    assert new[PSYCHIC_SHARD, 999]['count'] == old[BERRY, 999]['count']
    assert old[MEGA_RING, 1]['count'] == new[MEGA_RING, 1]['count']
    assert new[MEGA_RING, 1]['count'] == new[MEGA_RING, 1]['count'][:3] * (29 * 14)
    assert old_toss == 'b9aca1' and new_toss == 'b9a2a1a1'
    assert old_sell[POTION] != new_sell[POTION] == old_sell[BERRY] == new_sell[BERRY]
    return {
        'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
        'bag': {'unchanged_digits': [1, 99], 'corrected': [100, 999],
                'long_item_name_preserved': True, 'berry_and_key_pocket_preserved': True},
        'toss_counter': 100, 'sell_counter': 100,
    }
