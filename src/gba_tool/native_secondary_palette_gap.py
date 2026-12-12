"""Recycle a bounded fill interval beyond the native secondary palette copy."""

from .native_shorter_lz_tail import MANIFEST, NativeShorterLzTailRecovery, _manifest
from .rom import GBA_BASE, RomError


class _NativeSecondaryPaletteGap(NativeShorterLzTailRecovery):
    manifest_format = 'native-secondary-palette-padding-1'

    def _retired(self, gap):
        return any(a <= gap.start < gap.end <= b for a, b in self.rom.recycled_ranges)

    def _latest_dependencies(self, extensions):
        for extension in reversed(extensions):
            if self._retired(extension):
                return extension.manifest()['dependencies']
        return None

    def _check_original_asset(self, source, manifest):
        fill_start, fill_end = manifest.get('fill', (0x583BB0, 0x587A6C))
        palette = manifest['loaded_palette']
        descriptor = palette['descriptor']
        pointer = int.from_bytes(source[descriptor + 8:descriptor + 12], 'little') - GBA_BASE
        if (source[descriptor + 1] != 1 or palette['start'] != pointer + 192
                or palette['end'] != pointer + 416 or not palette['end'] <= fill_start <= self.start < self.end <= fill_end
                or source[fill_start:fill_end] != b'\xFF' * (fill_end - fill_start)):
            raise RomError('Native secondary palette and the following bounded fill differ')


class NativeSecondaryPaletteGapRecovery(_NativeSecondaryPaletteGap):
    start, end = 0x58486C, 0x584F48
    manifest_format = 'native-secondary-palette-gap-1'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap.json'),
                         '1fdfa9efc215599ae6eb492ff391cec3a1bb25f8876291180b18d57fec75b23b')

    def _dependencies(self):
        extensions = (NativeSecondaryPaletteGapExtensionRecovery, NativeSecondaryPalette5842GapRecovery,
                      *NEXT61_PALETTE_GAPS)
        super()._dependencies(self._latest_dependencies(extensions))


class NativeSecondaryPaletteGapExtensionRecovery(_NativeSecondaryPaletteGap):
    start, end = 0x585944, 0x585FFC
    manifest_format = 'native-secondary-palette-gap-extension-1'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_extension.json'),
                         '8b2521c66c21081e9c68ca869edf5ed22fdff0f3b41d95264dd51ddba306d686')

    def _dependencies(self):
        extensions = (NativeSecondaryPalette5842GapRecovery, *NEXT61_PALETTE_GAPS)
        super()._dependencies(self._latest_dependencies(extensions))
        if not self._retired(NativeSecondaryPaletteGapRecovery):
            raise RomError('Extended palette gap requires the original reviewed range')


class _NativeSecondaryPalettePairedGap(_NativeSecondaryPaletteGap):
    def _dependencies(self):
        super()._dependencies()
        start, end = self.sibling
        if not any(a <= start < end <= b for a, b in self.rom.recycled_ranges):
            if self.rom.read(start, end - start) != b'\xFF' * (end - start):
                raise RomError('Unretired adjacent secondary palette padding was modified')


class NativeSecondaryPalette38C8GapRecovery(_NativeSecondaryPalettePairedGap):
    start, end = 0x38C814, 0x38CE20
    sibling = (0x38C244, 0x38C774)

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_38c8.json'),
                         '7922430be56eed0284d21593d9245cf17096680ba8f01300f5dc1e3b8c908995')


class NativeSecondaryPalette38C2GapRecovery(_NativeSecondaryPalettePairedGap):
    start, end = 0x38C244, 0x38C774
    sibling = (NativeSecondaryPalette38C8GapRecovery.start, NativeSecondaryPalette38C8GapRecovery.end)

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_38c2.json'),
                         '57b23b2971a067eb57aa54eee2e42fb70185af85b287ceaee64ec52805f62466')


class NativeSecondaryPalette3858GapRecovery(_NativeSecondaryPaletteGap):
    start, end = 0x3858B8, 0x385D2C

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_3858.json'),
                         'afb7ebcfdac8dc26d06d7105125b625b1c0a395b0c34999bea8e2aa82a967738')


class NativeSecondaryPalette5842GapRecovery(_NativeSecondaryPaletteGap):
    start, end = 0x584248, 0x584864

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_5842.json'),
                         '7e9b1a0003dd0593074970b371c4b9b659955eb022dd7d66e611434b0d251f9a')

    def _dependencies(self):
        super()._dependencies(self._latest_dependencies(NEXT61_PALETTE_GAPS))
        if not all(self._retired(gap) for gap in (NativeSecondaryPaletteGapRecovery,
                                                  NativeSecondaryPaletteGapExtensionRecovery)):
            raise RomError('Continued palette gap requires both reviewed ranges')


class NativeSecondaryPaletteD078GapRecovery(_NativeSecondaryPaletteGap):
    start, end = 0xD0782C, 0xD07D48

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_d078.json'),
                         '3ba82313fbd5188285fe4a62070b21d5dff13fd80b9568b92ed67c0b9e5f935c')


class NativeSecondaryPalette379CGapRecovery(_NativeSecondaryPaletteGap):
    start, end = 0x379C78, 0x37A110

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_secondary_palette_gap_379c.json'),
                         '59a0d8998e8c2b2f238c01062129b39efc18e240ee11340c301dea6172af1c52')


class _NativeSecondaryPaletteContinuationGap(_NativeSecondaryPaletteGap):
    @classmethod
    def manifest(cls):
        filename = f'native_secondary_palette_gap_{cls.start >> 8:04x}.json'
        return _manifest(MANIFEST.with_name(filename), cls.manifest_sha256)

    def _dependencies(self):
        super()._dependencies(self._latest_dependencies(NEXT61_PALETTE_GAPS))
        if not all(self._retired(gap) for gap in self.predecessors):
            raise RomError('Secondary palette continuation requires its preceding reviewed ranges')


class NativeSecondaryPalette584FGapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x584F50, 0x58543C
    predecessors = (NativeSecondaryPalette5842GapRecovery,)
    manifest_sha256 = '139ebdbaf23dbfdfe59e16a9eb7136c7c84db147da16b6c0e5db9deb87ae55dd'


class NativeSecondaryPalette586DGapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x586D0C, 0x587154
    predecessors = (NativeSecondaryPalette584FGapRecovery,)
    manifest_sha256 = '34f678e8e5f69fb01d8aff6f0cc49f6aa2d8379b517a07cd650a109c952e675d'


class NativeSecondaryPalette5871GapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x58715C, 0x58751C
    predecessors = (NativeSecondaryPalette586DGapRecovery,)
    manifest_sha256 = '0f430fa3f2cbe33755f2914d475f503d5bf65649d0584a7aa27269b368166bcb'


class NativeSecondaryPalette5869GapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x586950, 0x586D00
    predecessors = (NativeSecondaryPalette5871GapRecovery,)
    manifest_sha256 = '44b7f0844804ad3edb7199bf4777e10c82494cfb49a23de03aefe790da83f315'


class NativeSecondaryPalette5860GapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x586054, 0x5863F8
    predecessors = (NativeSecondaryPalette5869GapRecovery,)
    manifest_sha256 = '695e1d54469b6d6eee8c4e49c6f1543b3000051a07ed52c94c3102b8b070cdee'


class NativeSecondaryPalette583EGapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x583E3C, 0x584128
    predecessors = (NativeSecondaryPalette5860GapRecovery,)
    manifest_sha256 = 'ba35fee331f10569cbf64c38d67307e79770be0aaeb480769a0d8ab811c84559'


class NativeSecondaryPalette5855GapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x58550C, 0x5857F8
    predecessors = (NativeSecondaryPalette583EGapRecovery,)
    manifest_sha256 = '13318ff3d414146119b6c02b172b7ad1a56fc5a60e4ed208a56a5ed910ff73fe'


class NativeSecondaryPalette583BGapRecovery(_NativeSecondaryPaletteContinuationGap):
    start, end = 0x583BB8, 0x583E18
    predecessors = (NativeSecondaryPalette5855GapRecovery,)
    manifest_sha256 = '6472d0082619072dd9ee8dbb6a96e1c5c55541d67b9bdc4ce28d2c78bc00522c'


NEXT58_PALETTE_GAPS = (
    NativeSecondaryPaletteGapExtensionRecovery,
    NativeSecondaryPalette38C8GapRecovery,
    NativeSecondaryPalette38C2GapRecovery,
    NativeSecondaryPalette3858GapRecovery,
)

NEXT59_PALETTE_GAPS = (
    NativeSecondaryPalette5842GapRecovery,
    NativeSecondaryPaletteD078GapRecovery,
    NativeSecondaryPalette379CGapRecovery,
)

NEXT61_PALETTE_GAPS = (
    NativeSecondaryPalette584FGapRecovery,
    NativeSecondaryPalette586DGapRecovery,
    NativeSecondaryPalette5871GapRecovery,
    NativeSecondaryPalette5869GapRecovery,
    NativeSecondaryPalette5860GapRecovery,
    NativeSecondaryPalette583EGapRecovery,
    NativeSecondaryPalette5855GapRecovery,
    NativeSecondaryPalette583BGapRecovery,
)
