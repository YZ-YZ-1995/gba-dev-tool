"""Verified native palette and map event padding on the next62 ROM."""

from .native_map_event_padding import NativeMapEventPaddingRecovery
from .native_secondary_palette_batch import _SecondaryPaletteBatch
from .native_shorter_lz_tail import MANIFEST, _manifest, _sha
from .rom import GBA_BASE


class NativeSecondaryPalette3645Batch(_SecondaryPaletteBatch):
    key = '3645'
    manifest_sha256 = 'f508715acce634eb231ea149de42c692b38889ea512721cd2366a1328542bb6e'


class NativeSecondaryPalette3719Batch(_SecondaryPaletteBatch):
    key = '3719'
    manifest_sha256 = 'e615c5b7a8ea35d067f4ff9683a660c14421d204f7ef0e163d0e1d0cbf08c449'


class NativeSecondaryPalette3735Batch(_SecondaryPaletteBatch):
    key = '3735'
    manifest_sha256 = '74f2e5bc3241a61c5d2d5bf2d8989522abe2d311bc989b9f0e93c9a3dec8d545'

    def _dependencies(self):
        rom = self.rom
        start, end = 0x9F67C4, 0x9F6834
        if not any(a <= start < end <= b for a, b in rom.recycled_ranges):
            super()._dependencies()
            return
        # The registered duplicate-map recovery redirects only this layout's grid pointer.
        rows = self.manifest()['dependencies']
        guard, = (row for row in rows if (row['start'], row['end']) == (end, end + 24))
        layout = bytearray(rom.source[end:end + 24])
        layout[12:16] = (GBA_BASE + 0x459750).to_bytes(4, 'little')
        super()._dependencies([dict(row, sha256=_sha(layout)) if row is guard else row for row in rows])


class NativeMapEventPadding9ECERecovery(NativeMapEventPaddingRecovery):
    start, end = 0x9ECE30, 0x9ED9B4

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_map_event_padding_9ece.json'),
                         '09588f9f9d43d3340a18cf6b56f160dcd9bbe9f95f8fd57a7fab72d436e3704b')


NEXT63_PALETTE_BATCHES = (NativeSecondaryPalette3645Batch, NativeSecondaryPalette3719Batch,
                          NativeSecondaryPalette3735Batch)
NEXT63_STOCK_PADDING = (*NEXT63_PALETTE_BATCHES, NativeMapEventPadding9ECERecovery)
