"""Check numbered berry rows through the native mGBA Bag menu."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from research_ue56_warp import Session
from test_next92_bag_quantity_mgba import STATE, STATE_SHA256, _open, _text
from test_item_icons_ui_mgba import record

ROWS = 0x0203CE78


def _number(game):
    row = game.read(game.word(ROWS), 24)
    assert row[:2] == b'\xf9\x08' and row[4:7] == b'\xfc\x11\x07'
    return row[2:4]


def verify(image, digest, previous):
    fixture = STATE.read_bytes()
    assert sha256(image.read_bytes()).hexdigest() == digest
    assert sha256(fixture).hexdigest() == STATE_SHA256
    with TemporaryDirectory(prefix='next93-berry-numbers-') as directory:
        game = Session(previous, Path(directory))
        try:
            _open(game, fixture, 704, 123)
            assert _number(game)[0] == 0xAC and _text(game) == 'b9a2a3a4'
        finally:
            game.close()
        game = Session(image, Path(directory))
        try:
            checked = []
            expected = [(item, item - 132) for item in range(133, 176)]
            expected += [(item, item - 660) for item in range(704, 728)]
            expected += [(762, 9), (763, 10), (764, 14), (765, 55)]
            for item, number in expected:
                _open(game, fixture, item, 123)
                assert _number(game) == bytes(0xA1 + int(digit) for digit in f'{number:02}'), item
                assert _text(game) == 'b9a2a3a4', item
                checked.append({'id': item, 'number': number, 'name': record(game.payload, item)[0]})
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'berry_entries': checked, 'quantity_control': 123}
