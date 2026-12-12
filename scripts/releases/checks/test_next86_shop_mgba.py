"""Buy the five new Mega Stones from the original Oldale clerk in mGBA."""

from test_item_icons_ui_mgba import pointer, u16


def inventory(data, site):
    assert data[site] == 0x86
    start = pointer(data, site + 1)
    items = []
    for offset in range(start, start + 256, 2):
        item = u16(data, offset)
        if item == 0:
            return items
        items.append(item)
    raise AssertionError('The native Oldale list is missing its terminator')
