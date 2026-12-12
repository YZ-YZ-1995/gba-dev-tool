"""Verify installed Pokédex prose through the actual mGBA Start menu."""

from PIL import Image

from research_ue56_warp import rgb_frame

DEX_VIEW = 0x02039B4C


def frame(session):
    raw, width, height, pitch, format_id = session.last
    assert (width, height) == (240, 160)
    return Image.frombytes('RGB', (width, height), rgb_frame(raw, width, height, pitch, format_id))
