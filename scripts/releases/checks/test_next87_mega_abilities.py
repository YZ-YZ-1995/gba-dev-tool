"""Audit every next87 Mega route, including the printed battle summary ability."""

from test_native_mega_feraligatr_mgba import INPUT, pulse

from test_next36_mega_mgba import await_frames

from test_ogerpon_mask_summary_mgba import A, DOWN, MAIN, PARTY_SCREEN, SUMMARY_SCREEN, key
from test_ogerpon_summary_profile_mgba import rendered


def _battle_summary(game):
    pulse(game, DOWN, 12)
    pulse(game, A, 55)
    await_frames(game, lambda: game.read(INPUT, 1) == b'\x16' and game.word(MAIN) == PARTY_SCREEN,
                 400, 'open battle party')
    game.run(40)
    for button in (A, DOWN, A):
        key(game, button)
    assert game.word(MAIN) == SUMMARY_SCREEN
    panel = rendered(game)
    return panel['name'], panel['description']
