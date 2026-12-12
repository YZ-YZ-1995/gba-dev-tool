"""Check opening notice removal, title, New Game and isolated Continue in mGBA."""

from ctypes import string_at

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

from gba_tool import native_startup_notice as notice
from gba_tool.resources import _decode_lz77
from research_ue56_warp import Session
from test_next42_kubfu_mgba import START

ARTIFACTS = ROOT / 'artifacts'

MAIN = 0x030022C4
SLATE, INTRO, TITLE, NEW_GAME = 0x0816CEAD, 0x0816CC01, 0x080AAB2D, 0x0802F6B1
SHARED_PALETTE = 0xDC3D54


def mapped_read(game, address, size):
    descriptor, = (row for row in game.descriptors
                   if row['ptr'] and not row['offset'] and row['start'] <= address
                   and address + size <= row['start'] + row['len'])
    return string_at(descriptor['ptr'] + address - descriptor['start'], size)


def pixels(game):
    frame, w, h, pitch, fmt = game.last
    assert (w, h) == (240, 160) and fmt in (0, 1, 2)
    pixel_size = 4 if fmt == 1 else 2
    stride = w * pixel_size
    return b''.join(frame[y * pitch:y * pitch + stride] for y in range(h)), pixel_size


def prove_slate_resources(game):
    for (_, start, end, _), (address, decoded_size) in zip(
            notice.NOTICE_OWNERS[1:], ((0x06000000, 19200), (0x06005800, 1920))):
        decoded, consumed = _decode_lz77(game.payload[start:end], decoded_size, allow_overrun=True)
        assert len(decoded) == decoded_size and consumed == end - start
        assert mapped_read(game, address, decoded_size) == decoded
    assert mapped_read(game, 0x05000000, 32) == game.payload[SHARED_PALETTE:SHARED_PALETTE + 32]
