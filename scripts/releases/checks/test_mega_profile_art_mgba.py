"""Compare an installed same-species Mega's visible back and native front loader."""

import struct

from gba_tool.resources import _decode_lz77
from gba_tool.rom import GBA_BASE


def ordinary_assets(payload, species):
    output = []
    for reference in (0x128, 0x12C, 0x130, 0x134):
        table = struct.unpack_from('<I', payload, reference)[0] - GBA_BASE
        pointer = struct.unpack_from('<I', payload, table + species * 8)[0] - GBA_BASE
        assert 0 <= pointer <= len(payload) - 4
        decoded, _ = _decode_lz77(payload[pointer:pointer + 0x4000], 0x10000, allow_overrun=True)
        output.append(decoded)
    return tuple(output)
