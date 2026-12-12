"""Reproduce and check Berry Tag navigation across rows without tags in mGBA."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from research_ue56_warp import Session
from test_next93_berry_tags_mgba import (
    BAG, CANCEL, CONFIRM, MAIN_CALLBACK, NORTH, NO_TAG_ACTIONS, SELECTED_ITEM, SOUTH, STATE,
    TAG_ACTIONS, TAG_CALLBACK, _open, _tag, pulse,
)


def _trace(game, fixture, items, cursor, buttons):
    assert _open(game, fixture, items, cursor) == TAG_ACTIONS
    pulse(game, CONFIRM, 125)
    seen = [_tag(game)]
    for button in buttons:
        pulse(game, button, 125)
        seen.append(_tag(game))
    return seen


def _return_to_bag(game, item):
    pulse(game, CANCEL, 125)
    assert game.word(MAIN_CALLBACK) == BAG
    pulse(game, CONFIRM, 70)
    selected = int.from_bytes(game.read(SELECTED_ITEM, 2), 'little')
    assert selected == item, (selected, item)
    return selected


def verify(image, digest, previous):
    assert sha256(image.read_bytes()).hexdigest() == digest
    fixture = STATE.read_bytes()
    gap = [133, 704, 762]
    full = [*range(133, 156), *range(704, 728), 762, 763, 764]
    assert len(full) == 50
    with TemporaryDirectory(prefix='next94-berry-tags-') as directory:
        game = Session(previous, Path(directory))
        try:
            old_down = _trace(game, fixture, gap, 0, (SOUTH,))
            old_up = _trace(game, fixture, gap, 2, (NORTH,))
            assert old_down == [1, 1] and old_up == [9, 9]
        finally:
            game.close()
        game = Session(image, Path(directory))
        try:
            down = _trace(game, fixture, gap, 0, (SOUTH, SOUTH, NORTH, NORTH, SOUTH))
            bag_down = _return_to_bag(game, 762)
            up = _trace(game, fixture, gap, 2, (NORTH,))
            bag_up = _return_to_bag(game, 133)
            many = _trace(game, fixture, full, 22, (SOUTH,) * 4 + (NORTH,) * 3)
            no_tag_ahead = _trace(game, fixture, [133, 704, 765], 0, (SOUTH, SOUTH, NORTH))
            adjacent = _trace(game, fixture, [133, 134, 763], 0, (SOUTH, SOUTH, NORTH, NORTH))
            assert _open(game, fixture, [704]) == NO_TAG_ACTIONS
            pulse(game, CONFIRM, 125)
            assert game.word(MAIN_CALLBACK) != TAG_CALLBACK
            assert down == [1, 9, 9, 1, 1, 9] and up == [9, 1], (down, up)
            assert many == [23, 9, 10, 14, 14, 10, 9, 23], many
            assert no_tag_ahead == [1, 1, 1, 1], no_tag_ahead
            assert adjacent == [1, 2, 10, 2, 1], adjacent
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'next93': {'down': old_down, 'up': old_up}, 'next94': {'down': down, 'up': up},
            'full_pocket': many, 'no_tag_ahead': no_tag_ahead, 'adjacent_tag_control': adjacent,
            'return_to_bag_item_ids': {'down': bag_down, 'up': bag_up}, 'missing_tag_action_hidden': True}
