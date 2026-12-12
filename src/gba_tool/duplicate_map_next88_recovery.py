"""Reuse the identical native grid for map 37:41."""

from hashlib import sha256

from .duplicate_maps_next78_recovery import DuplicateMapsNext78Recovery, GROUPS, _word
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError


OWNER = (37, 41, 0xAE10C8, 0xAE10EC)
GROUP = (*GROUPS[1][:3], (OWNER,))


class DuplicateMapNext88Recovery(DuplicateMapsNext78Recovery):
    groups = (GROUP,)

    def _false_refs(self, data):
        # The native reader loads one full Thumb callback per aligned entry.
        # The apparent pointer crosses two adjacent entries in its table.
        if (data[0x8AB14:0x8AB38] != self.rom.source[0x8AB14:0x8AB38]
                or _word(data, 0x8AB34) != 0x08497444
                or _word(data, 0x497488) != 0x0808AE05
                or _word(data, 0x49748C) != 0x0808AE11):
            raise RomError('Duplicate map callback table owner differs')
        refs = {0x49748B: 0x08AE1108}
        if data is self.rom.source:
            return refs

        # The second apparent pointer only occurs in the recompressed front sheet.
        start, end = 0x135EFD0, 0x135F234
        cell = _word(data, 0x128) - GBA_BASE + 8 * 666
        encoded = data[start:end]
        if (_word(data, cell) != GBA_BASE + start
                or sha256(encoded).hexdigest() != '861aecce2eb10f6515029660c5e6432137faf9858ecb6b1e0883b96c261ecbc2'):
            raise RomError('Duplicate map front sheet owner differs')
        decoded, consumed = _decode_lz77(encoded, 2048, allow_overrun=True)
        if len(decoded) != 2048 or consumed != len(encoded):
            raise RomError('Duplicate map front sheet stream differs')
        refs[0x135F195] = 0x0AAE111F
        return refs
