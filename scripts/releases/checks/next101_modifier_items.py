"""Decode the modifier's item graphics in WRAM before uploading them."""

from gba_tool.compressed_static_icons import _bl
from gba_tool.wind_abilities import _assemble, _call

CODE_START = 0x1F82200
ITEM_TILES = 0x06012000
ITEM_PALETTE = 0x02037DF4
SWIZZLE = 0x081AFE45


def _tiles():
    # Allow a legacy final LZ token to extend past the 288-byte image in scratch.
    return _assemble([
        ('h', 0xB510, 0xB0CE, 0x4669, 0xDF11, 0x4668),
        ('ldr', 1, ITEM_TILES), *_call(SWIZZLE), ('h', 0xB04E, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _palette():
    return _assemble([
        ('h', 0xB510, 0xB08E, 0x4669, 0xDF11, 0x4668),
        ('ldr', 1, ITEM_PALETTE), ('h', 0x2210, 0xDF0B, 0xB00E, 0xBD10),
    ])


def apply(runtime, runtime_start):
    for site, before, code in (
        (0x1F8030C, '0b4904221202', _bl(0x1F8030C, CODE_START) + b'\x08\xe0'),
        (0x1F80330, '1b4912df', _bl(0x1F80330, CODE_START + len(_tiles()))),
    ):
        at = site - runtime_start
        if runtime[at:at + len(code)] != bytes.fromhex(before):
            raise ValueError(f'Unexpected modifier item instruction at {site:#x}')
        runtime[at:at + len(code)] = code


def patches():
    code = _tiles() + _palette()
    return [(CODE_START, b'\xff' * len(code), code)]
