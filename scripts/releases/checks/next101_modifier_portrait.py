"""Decode next101's native art formats for the 5.5 modifier previews."""

import struct

from gba_tool.compressed_static_icons import _bl
from gba_tool.wind_abilities import _assemble, _call

CODE_START = 0x1F82000
ICON_PALETTE_DESTINATION = 0x02037934
PORTRAIT_DESTINATION = 0x06010C00
ALLOCATE, FREE = 0x08000B39, 0x08000B61


def _icon_palettes():
    # Each native palette has its own pointer, including expanded palette slots.
    return _assemble([
        ('h', 0xB570, 0x0004), ('ldr', 5, ICON_PALETTE_DESTINATION), ('h', 0x2606),
        ('label', 'next'), ('h', 0x6820, 0x0029, 0x2210, 0xDF0B),
        ('h', 0x3408, 0x3520, 0x3E01), ('b', 1, 'next'), ('h', 0xBD70),
    ])


def _party_icon():
    # A compressed icon stores one VRAM-safe frame. Both legacy slots use it.
    return _assemble([
        ('h', 0x0E43, 0x2B06), ('b', 1, 'raw'),
        ('h', 0xB510, 0x000C, 0xDF12, 0x0020, 0x2102, 0x0209, 0x1861),
        ('h', 0x2201, 0x0212, 0xDF0B, 0xBD10),
        ('label', 'raw'), ('h', 0x2202, 0x0212, 0xDF0B, 0x4770),
    ])


def _portrait():
    # Decode all source frames in work RAM. Only the first frame owns OBJ VRAM.
    return _assemble([
        ('h', 0xB570, 0x0004, 0x6800, 0x0A00, 0x2108, 0x0209, 0x4288),
        ('b', 3, 'clear'), ('h', 0x0089, 0x4288), ('b', 8, 'clear'),
        # Some original streams extend up to one final LZ token past the declared size.
        ('h', 0x3014), *_call(ALLOCATE), ('h', 0x2800), ('b', 0, 'clear'),
        ('h', 0x0005, 0x0020, 0x0029, 0xDF11, 0x0028),
        ('ldr', 1, PORTRAIT_DESTINATION), ('h', 0x2204, 0x0212, 0xDF0B, 0x0028),
        *_call(FREE), ('h', 0xBD70),
        ('label', 'clear'), ('ldr', 0, 0), ('h', 0xB401, 0x4668),
        ('ldr', 1, PORTRAIT_DESTINATION), ('ldr', 2, 0x01000400),
        ('h', 0xDF0B, 0xBC01, 0xBD70), ('label', 'call'), ('h', 0x4718),
    ])


def apply(runtime, runtime_start):
    """Patch only the modifier's inline graphics calls."""
    for site, before, offset, padding in (
        (0x1F7CE9C, '0068514930220bdf', 0, b'\xc0\x46' * 2),
        (0x1F7D110, '274a0bdf', len(_icon_palettes()), b''),
        (0x1F80362, '0d4912df', len(_icon_palettes()) + len(_party_icon()), b''),
        (0x1F8038C, '12df', None, b''),
    ):
        expected = bytes.fromhex(before)
        at = site - runtime_start
        if runtime[at:at + len(expected)] != expected:
            raise ValueError(f'Unexpected modifier graphics instruction at {site:#x}')
        value = struct.pack('<H', 0xDF11) if offset is None else _bl(site, CODE_START + offset) + padding
        runtime[at:at + len(expected)] = value
    # The expanded header uses OBJ slot 4. The two large previews share slot 7.
    for site, before, after in (
        (0x1F7CEF2, '4c22', '7c22'),
        (0x1F7CF30, '4d22', '7d22'),
        (0x1F803A0, '947d0302', 'f47d0302'),
    ):
        at = site - runtime_start
        expected = bytes.fromhex(before)
        if runtime[at:at + len(expected)] != expected:
            raise ValueError(f'Unexpected modifier picture palette at {site:#x}')
        runtime[at:at + len(expected)] = bytes.fromhex(after)


def patches():
    code = _icon_palettes() + _party_icon() + _portrait()
    return [(CODE_START, b'\xff' * len(code), code)]
