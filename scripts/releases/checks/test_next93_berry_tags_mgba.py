"""Check the native Berry Tag menu and both viewer navigation directions."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.native_berry_tags import MENU_POINTER, SELECTED_ITEM
from gba_tool.rom import GBA_BASE
from probe_item_compaction_save import POCKETS, encode_slots
from research_ue56_warp import Session
from test_item_icons_ui_mgba import BAG, MAIN_CALLBACK, STATE, setup
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import CANCEL, CONFIRM, NORTH, RIGHT, SOUTH, START, pulse
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2

TAG_POINTER, TAG_OFFSET, TAG_CALLBACK = 0x0203BCF4, 0x1800, 0x08177C55
TAG_ACTIONS = bytes((9, 14, 0, 3, 1, 4))
NO_TAG_ACTIONS = TAG_ACTIONS[2:]
ALIASES = {762: 9, 763: 10, 764: 14}


def _open(game, fixture, items, cursor=0):
    setup(game, fixture)
    address, count = POCKETS[3]
    key, = struct.unpack('<H', game.read(game.word(SAVE_2) + KEY_OFFSET, 2))
    write(game, address, encode_slots([(item, 1) for item in items], count, key))
    for button in (START, CONFIRM, RIGHT, RIGHT, RIGHT, *([SOUTH] * cursor), CONFIRM):
        pulse(game, button, 70)
    assert game.word(MAIN_CALLBACK) == BAG
    assert game.read(SELECTED_ITEM, 2) == struct.pack('<H', items[cursor])
    state = game.word(MENU_POINTER)
    actions = game.word(state + 0x820) - GBA_BASE
    length = game.read(state + 0x828, 1)[0]
    return game.payload[actions:actions + length]


def _tag(game):
    assert game.word(MAIN_CALLBACK) == TAG_CALLBACK, hex(game.word(MAIN_CALLBACK))
    return int.from_bytes(game.read(game.word(TAG_POINTER) + TAG_OFFSET, 2), 'little')


def verify(image, digest):
    assert sha256(image.read_bytes()).hexdigest() == digest
    fixture = STATE.read_bytes()
    with TemporaryDirectory(prefix='next93-berry-tags-') as directory:
        game = Session(image, Path(directory))
        try:
            expected = {133: 1, 175: 43, **ALIASES}
            for item, number in expected.items():
                assert _open(game, fixture, [item]) == TAG_ACTIONS
                pulse(game, CONFIRM, 125)
                assert _tag(game) == number, item

            unsupported = [704, 727, 765]
            for item in unsupported:
                assert _open(game, fixture, [item]) == NO_TAG_ACTIONS
                pulse(game, CONFIRM, 125)
                assert game.word(MAIN_CALLBACK) != TAG_CALLBACK, item

            assert _open(game, fixture, [704, 762, 763, 764, 765], 1) == TAG_ACTIONS
            pulse(game, CONFIRM, 125)
            assert _tag(game) == 9
            trace = []
            for button, number in ((NORTH, 9), (SOUTH, 10), (SOUTH, 14), (SOUTH, 14),
                                   (NORTH, 10), (NORTH, 9), (NORTH, 9)):
                pulse(game, button, 125)
                selected = _tag(game)
                assert selected == number, (button, selected, number)
                trace.append(selected)
            pulse(game, CANCEL, 125)
            assert game.word(MAIN_CALLBACK) == BAG

            full = [*range(704, 728), *range(133, 157), 762, 763]
            assert _open(game, fixture, full, 48) == TAG_ACTIONS
            pulse(game, CONFIRM, 125)
            assert _tag(game) == 9
            for button, number in ((SOUTH, 10), (SOUTH, 10), (NORTH, 9)):
                pulse(game, button, 125)
                assert _tag(game) == number
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'open_native_numbers': expected,
            'missing_tag_options_hidden': unsupported, 'scroll_numbers': trace, 'full_pocket_scroll': True}
