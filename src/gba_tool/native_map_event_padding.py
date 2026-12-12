"""Recover the pointer-free padding between verified native map event packs."""

from .native_shorter_lz_tail import MANIFEST, NativeShorterLzTailRecovery, _manifest, _sha
from .rom import RomError


class NativeMapEventPaddingRecovery(NativeShorterLzTailRecovery):
    start, end = 0x9F7780, 0x9F8878
    manifest_format = 'native-map-event-padding-1'
    recovery_label = 'Recover the unused stock map event padding'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_map_event_padding.json'),
                         'dd864bbb811a23644597a5e152723f77cdd41409de0fe9283f2a8b93b855d08a')

    def _check_original_asset(self, source, manifest):
        start, end = manifest['padding']
        if not start <= self.start < self.end <= end or any(source[start:end]):
            raise RomError('Bounded map event padding differs from the verified source')

    def _dependencies(self):
        guard = (0x9F8878, 0x9F98CC)
        if self.end != guard[0]:
            super()._dependencies()
            return
        from .native_stock_padding_next70 import NativeMapEventPadding9F89BCRecovery, NativeMapEventPadding9F95F4Recovery

        rom = self.rom
        recovered = [(owner.start, owner.end) for owner in (NativeMapEventPadding9F89BCRecovery,
                     NativeMapEventPadding9F95F4Recovery)
                     if any(a <= owner.start < owner.end <= b for a, b in rom.recycled_ranges)]
        if not recovered:
            super()._dependencies()
            return
        rows = self.manifest()['dependencies']
        row, = (item for item in rows if (item['start'], item['end']) == guard)
        super()._dependencies([item for item in rows if item is not row])
        start, end = guard
        raw = bytearray(rom.read(start, end - start))
        # The registered next70 owners validate these exact subranges separately.
        for a, b in recovered:
            raw[a - start:b - start] = rom.source[a:b]
        if _sha(raw) != row['sha256']:
            raise RomError('Stock animation loader or neighboring stream changed')
