"""Reuse one identical native grid for three Map Group 37 layouts."""

from hashlib import sha256
from struct import pack

from .duplicate_maps_next78_recovery import DuplicateMapsNext78Recovery, GROUPS, _word
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError


MAP_37_27 = (37, 27, 0xAD8714, 0xAD8738)
GROUP = (*GROUPS[1][:3], (
    (37, 11, 0xACEEB0, 0xACEED4),
    (37, 24, 0xAD3F58, 0xAD3F7C),
    MAP_37_27,
))

# Apparent ROM addresses inside complete, unchanged LZ graphics streams.
# A species ID denotes a front/back sheet table entry rooted through the header.
ORIGINS = (
    (0x11CCD1A, 0x0CACEF9B, 0x11CC554, 0x11CCD27, 4096, 0x128, 73,
     '6aef39ebdffca8e3d17eecc28e16278c7231afdf15e4c4a311cb77403e581c59'),
    (0x1333857, 0x0AAD3FC6, 0x1333580, 0x1333867, 2048, 0x12C, 555,
     'afae30eff4f167c995d0e7491f65d2ba15733800cb46792bd342fb123c1cc228'),
    (0x14E6040, 0x08AD4000, 0x14E5838, 0x14E62A5, 4096, 0x128, 6,
     '1de49d2fc5a62c68bc672448e72250d8546f55c39de05e83debf865a7b78a63a'),
    (0xE19FDB, 0x0AAD8803, 0xE19180, 0xE1AFEF, 15808, 0x3DF7C8, None,
     '0f6fe53da68e666a910c73a3e65b8d30a5b772af7e2fed271e70538bae85110a'),
)


def prior_padding_guard(rom, start, end, data):
    """Use the original grid pointer when checking the pre-next87 layout guard."""
    if (start, end) != (0xAD8834, 0xAD884C):
        return data
    grid, donor = MAP_37_27[-1], GROUP[2][-1]
    if (any(a <= grid < start <= b for a, b in rom.recycled_ranges)
            and _word(data, 12) == GBA_BASE + donor):
        return data[:12] + pack('<I', GBA_BASE + grid) + data[16:]
    return data


class DuplicateMapNext87Recovery(DuplicateMapsNext78Recovery):
    groups = (GROUP,)

    def _false_refs(self, data):
        references = {}
        for site, value, start, end, size, root, species, digest in ORIGINS:
            cell = root if species is None else _word(data, root) - GBA_BASE + 8 * species
            packed = data[start:end]
            if (_word(data, cell) != GBA_BASE + start or not start <= site <= end - 4
                    or sha256(packed).hexdigest() != digest):
                raise RomError('Duplicate map native graphics reference owner differs')
            decoded, length = _decode_lz77(packed, size, allow_overrun=True)
            if len(decoded) != size or length != len(packed) or _word(data, site) != value:
                raise RomError('Duplicate map graphics token stream differs')
            references[site] = value
        return references
