"""Match the actual Dudunsparce sprites in a normal isolated mGBA battle."""

import ctypes

from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[3]

from test_native_mega_feraligatr_mgba import MONS, PARTY, choosing, halfword

SPECIES = 1276
SPECIES_SYMBOL = 'SPECIES_DUDUNSPARCE_TWO_SEGMENT'
STATE = ROOT / 'artifacts/emulator/geometry-night-warp-1/after.state'

FRAME_SIZE = 2048
DISPLAY_MAPPINGS = {
    0x04000000: (1024, 0),
    0x05000000: (1024, 0xFF000000),
    0x06000000: (98304, 0xFF000000),
    0x07000000: (1024, 0xFF000000),
}


def read_display(session, address):
    size, mask = DISPLAY_MAPPINGS[address]
    for row in session.descriptors:
        if (row['start'] == address and row['len'] == size and row['select'] == mask
                and row['ptr'] and row['flags'] == row['offset'] == row['disconnect'] == 0):
            return ctypes.string_at(row['ptr'], size)
    raise AssertionError(f'Unexpected mGBA display memory descriptor at {address:#x}')


def visible_battle_sprites(session, assets):
    oam = read_display(session, 0x07000000)
    palettes = read_display(session, 0x05000000)[0x200:]
    tiles = read_display(session, 0x06000000)[0x10000:]
    display_control = struct.unpack_from('<H', read_display(session, 0x04000000))[0]
    # Enabled 1D OBJ tiles, visible display, and as drawn native 64x64 OAM sprites.
    assert display_control & 0x10C0 == 0x1040, hex(display_control)
    matches = {}
    for index, (attr0, attr1, attr2, _) in enumerate(struct.iter_unpack('<4H', oam)):
        if attr0 & 0xE200 or attr1 >> 14 != 3:
            continue
        x, y = attr1 & 0x1FF, attr0 & 0xFF
        if x >= 240 or y >= 112:
            continue
        start, palette_slot = (attr2 & 0x3FF) * 32, attr2 >> 12
        palette = palettes[palette_slot * 32:(palette_slot + 1) * 32]
        side = 'back' if x < 120 else 'front'
        stream = assets[f'{side}_sprite']
        for palette_name in ('normal', 'shiny'):
            if palette != assets[f'{palette_name}_palette']:
                continue
            for offset in range(0, len(stream), FRAME_SIZE):
                if tiles[start:start + FRAME_SIZE] == stream[offset:offset + FRAME_SIZE]:
                    matches[side] = {'origin': [x, y], 'oam_entry': index, 'obj_tile_offset': start,
                                     'obj_palette_slot': palette_slot, 'sprite_frame': offset // FRAME_SIZE,
                                     'palette': palette_name, 'bytes_matched': FRAME_SIZE + 32}
                    break
    return matches
