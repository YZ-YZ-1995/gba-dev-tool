"""Compare held-mask summary types and abilities after native Give and Take."""

from hashlib import sha256

from research_ue56_warp import rgb_frame

from test_ogerpon_mask_summary_mgba import MAIN, SUMMARY_SCREEN
from test_paldean_wooper_summary_mgba import icons


def section(rgb, y0, y1):
    return b''.join(rgb[(y * 240 + 86) * 3:(y * 240 + 235) * 3] for y in range(y0, y1))


def rendered(game):
    assert game.word(MAIN) == SUMMARY_SCREEN
    rgb = rgb_frame(*game.last)
    return {'types': icons(game), 'name': sha256(section(rgb, 75, 88)).hexdigest(),
            'description': sha256(section(rgb, 90, 119)).hexdigest()}
