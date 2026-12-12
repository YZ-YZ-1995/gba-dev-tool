"""Encode the original startup notice pixels for the native boot compositor."""

from collections import Counter
from struct import Struct

from .resources import decode_4bpp_tiles, encode_4bpp_tiles


WIDTH, HEIGHT = 240, 160
WHITE, SHADOW = 12, 11
MASK_BYTES = WIDTH * HEIGHT // 8
OFFSET = Struct('<H')
CORRECTION = Struct('<HH')
END = CORRECTION.pack(0xFFFF, 0)


def _backdrop(row):
    colors = Counter(color for color in row if color not in (WHITE, SHADOW)).most_common(2)
    primary = colors[0][0] if colors else 0
    if len(colors) < 2 or colors[1][1] * 3 < colors[0][1]:
        return primary | (primary << 4), []

    secondary = colors[1][0]
    phase = None
    flips = []
    for x, color in enumerate(row):
        if color not in (primary, secondary):
            continue
        current = (x & 1) ^ (color == secondary)
        if phase is not None and current != phase:
            flips.append(x)
        elif phase is None and current:
            primary, secondary = secondary, primary
            current = 0
        phase = current
    return primary | (secondary << 4), flips


def _predicted(mask, y, palette, flips):
    start = y * WIDTH
    switches = set(flips)
    row = bytearray()
    phase = 0
    for x in range(WIDTH):
        phase ^= x in switches
        point = start + x
        previous = point - WIDTH - 1
        if mask[point >> 3] & (1 << (point & 7)):
            color = WHITE
        elif x and y and mask[previous >> 3] & (1 << (previous & 7)):
            color = SHADOW
        else:
            color = (palette >> (((x & 1) ^ phase) * 4)) & 15
        row.append(color)
    return row


def encode(tiles):
    """Store the glyph mask, dither rows and exact corrections to the original tiles."""
    rows = decode_4bpp_tiles(tiles, WIDTH, HEIGHT)
    mask = bytes(
        sum((row[x + bit] == WHITE) << bit for bit in range(8))
        for row in rows for x in range(0, WIDTH, 8)
    )
    background = bytearray()
    corrections = bytearray()
    for y, row in enumerate(rows):
        palette, flips = _backdrop(row)
        background.extend(bytes((palette, len(flips), *flips)))
        predicted = _predicted(mask, y, palette, flips)
        for x, (actual, synthesized) in enumerate(zip(row, predicted, strict=True)):
            if actual != synthesized:
                corrections.extend(CORRECTION.pack(y * WIDTH + x, actual))
    background.extend(b'\0' * (len(background) & 1))
    start = MASK_BYTES + OFFSET.size + len(background)
    recipe = mask + OFFSET.pack(start) + background + corrections + END
    assert decode(recipe) == tiles
    return recipe


def decode(recipe):
    """Validate the recipe and reconstruct exact GBA tile bytes."""
    cursor = MASK_BYTES + OFFSET.size
    if len(recipe) < cursor + 2 * HEIGHT + CORRECTION.size or not recipe.endswith(END):
        raise ValueError('Startup pixel recipe lacks rows or its final sentinel')
    start, = OFFSET.unpack_from(recipe, MASK_BYTES)
    if start & 1 or not cursor + 2 * HEIGHT <= start <= len(recipe) - CORRECTION.size:
        raise ValueError('Startup pixel recipe correction offset differs')
    if (len(recipe) - start) % CORRECTION.size:
        raise ValueError('Startup pixel recipe contains a partial correction')

    mask = recipe[:MASK_BYTES]
    rows = []
    for y in range(HEIGHT):
        if cursor + 2 > start:
            raise ValueError('Startup pixel recipe contains a partial backdrop row')
        palette, count = recipe[cursor:cursor + 2]
        cursor += 2
        flips = recipe[cursor:cursor + count]
        cursor += count
        if (cursor > start or flips != bytes(sorted(set(flips)))
                or (flips and not 0 < flips[0] <= flips[-1] < WIDTH)):
            raise ValueError('Startup pixel recipe backdrop switches differ')
        rows.append(_predicted(mask, y, palette, flips))
    if start != cursor + (cursor & 1) or any(recipe[cursor:start]):
        raise ValueError('Startup pixel recipe backdrop padding differs')

    previous = -1
    for position, color in CORRECTION.iter_unpack(recipe[start:-CORRECTION.size]):
        if not previous < position < WIDTH * HEIGHT or color > 15:
            raise ValueError('Startup pixel recipe contains an invalid correction')
        y, x = divmod(position, WIDTH)
        rows[y][x] = color
        previous = position
    return encode_4bpp_tiles(rows)
