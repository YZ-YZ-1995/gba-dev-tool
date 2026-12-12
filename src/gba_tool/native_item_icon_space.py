"""Reclaim bounded fill after a native VRAM graphic and before map 37:107."""

from .compressed_map_rows import _references
from .native_shorter_lz_tail import MANIFEST, NativeShorterLzTailRecovery, _manifest, _sha
from .resources import _decode_lz77
from .rom import RomError


DATA = MANIFEST.with_name('item_icon_space_padding.json')
DATA_SHA256 = '49e267643a1cf7919d0cc8af13cc3ce22ab99f2bad4d2ecabf2cfbf03a0f98d9'
GRAPHIC_START = 0xF86DD8
GRAPHIC_END = 0xF88523
MAP_HEADER = 0xF891BC
DECODED_BYTES = 0x4000


class _ItemIconSpaceRecovery(NativeShorterLzTailRecovery):
    manifest_format = 'native-item-icon-space-padding-1'
    recovery_label = 'Recover bounded fill for item icons'

    @classmethod
    def manifest(cls):
        document = _manifest(DATA, DATA_SHA256)
        window = document['windows'][f'{cls.start:06x}']
        return {**document, **window, 'references': []}

    def _check_original_asset(self, source, manifest):
        if not (GRAPHIC_END < self.start < self.end < MAP_HEADER
                and source[GRAPHIC_END:MAP_HEADER] == b'\xFF' * (MAP_HEADER - GRAPHIC_END)):
            raise RomError('Original fill between the VRAM graphic and map header differs')
        decoded, consumed = _decode_lz77(source[GRAPHIC_START:GRAPHIC_END], DECODED_BYTES, allow_overrun=True)
        if (consumed != GRAPHIC_END - GRAPHIC_START or consumed != manifest['active_frame_consumed']
                or len(decoded) != DECODED_BYTES or _sha(decoded) != manifest['active_frame_sha256']):
            raise RomError('Native VRAM LZ stream does not end at the verified boundary')

    def _references(self, data):
        return set(_references(data, [dict(start=self.start - 8, end=self.end + 8)]))


ITEM_ICON_SPACE_RECOVERIES = tuple(
    type(f'ItemIconSpace{start:06X}Recovery', (_ItemIconSpaceRecovery,), {'start': start, 'end': end})
    for start, end in ((0xF8852C, 0xF887D4), (0xF888D8, 0xF88A88), (0xF89018, 0xF891B4))
)

# Keep generated recovery classes importable by qualified name in startup snapshots.
globals().update((owner.__name__, owner) for owner in ITEM_ICON_SPACE_RECOVERIES)
