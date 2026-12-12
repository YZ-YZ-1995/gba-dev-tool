"""Audit all retained and repurposed item descriptions in native mGBA panels."""

from hashlib import sha256

from PIL import Image

from test_item_icons_ui_mgba import rgb_frame


def description_frame(game, menu, image_path=None):
    raw, width, height, pitch, fmt = game.last
    frame = Image.frombytes('RGB', (width, height), rgb_frame(raw, width, height, pitch, fmt))
    if image_path is not None:
        frame.save(image_path)
    pixels = frame.load()
    lines = []
    for top in (106, 122, 138):
        if menu == 'bag':
            ink = [x for y in range(top, top + 13) for x in range(2, 110) if min(pixels[x, y]) >= 180]
        else:
            ink = [x for y in range(top, top + 13) for x in range(2, 110) if max(pixels[x, y]) <= 145]
        if len(ink) >= 4:
            lines.append({'left': min(ink), 'right': max(ink), 'ink_pixels': len(ink)})
    return {'lines': lines, 'sha256': sha256(frame.crop((2, 106, 110, 151)).tobytes()).hexdigest()}
