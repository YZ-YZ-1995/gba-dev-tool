"""Retire bounded padding after the old monster sprite-frame lookup table."""

from . import frame_compaction
from .native_shorter_lz_tail import MANIFEST, NativeShorterLzTailRecovery, _manifest
from .rom import RomError


PADDING_END = 0xF54AA0


class NativeFramePaddingRecovery(NativeShorterLzTailRecovery):
    start, end = 0xF53900, 0xF53E14
    manifest_format = 'native-frame-padding-1'

    def __init__(self, rom, adapter, resources, authorize_owned):
        super().__init__(rom, adapter, resources, authorize_owned)
        self.frame_lookup = frame_compaction.FrameCompaction(rom)

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_frame_padding1.json'),
                         '23b11d763c5f5e8fc0224c974fce49405dd5d7dbf6413d841f3f1816fcc363e8')

    def _check_original_asset(self, source, manifest):
        first = frame_compaction.FREED_SPAN[1]
        if source[first:PADDING_END] != b'\xFF' * (PADDING_END - first):
            raise RomError('Original sprite frame table padding differs')

    def _dependencies(self):
        rows = self.manifest()['dependencies']
        for extension in FRAME_PADDING_EXTENSIONS:
            if any(a <= extension.start < extension.end <= b for a, b in self.rom.recycled_ranges):
                rows = [row for row in rows if (row['start'], row['end']) != extension.padding_fence]
                rows.extend(extension.manifest()['dependencies'])
        self._check_frame_lookup(rows)

    def _check_frame_lookup(self, rows):
        super()._dependencies(rows)
        if not self.frame_lookup.active or self.frame_lookup.validate():
            raise RomError('Sprite frame table must retain its folded native lookups')
        table = self.rom.pointer(frame_compaction.REFERENCES[0])
        if frame_compaction.SOURCE_TABLE <= table < PADDING_END:
            raise RomError('Sprite frame lookup still uses the original table region')


class NativeFramePaddingSecondRecovery(NativeFramePaddingRecovery):
    start, end = 0xF5400C, 0xF544B0

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_frame_padding2.json'),
                         'f6ed10312a88efa19ad385986f568d949e1b535e521ab40707cdd89786d834b5')


class NativeFramePaddingExtensionRecovery(NativeFramePaddingRecovery):
    manifest_format = 'native-frame-padding-extension-1'

    def _dependencies(self):
        self._check_frame_lookup(self.manifest()['dependencies'])
        for owner in (NativeFramePaddingRecovery, NativeFramePaddingSecondRecovery):
            if not any(a <= owner.start < owner.end <= b for a, b in self.rom.recycled_ranges):
                raise RomError('Frame padding extension requires both original reviewed ranges')


class NativeFramePaddingRightRecovery(NativeFramePaddingExtensionRecovery):
    start, end = 0xF544B8, 0xF54A98
    padding_fence = (0xF544B0, 0xF54AC0)

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_frame_padding_right.json'),
                         '1f4d6b27eac05b44327bf104f67b3ced851a1ec415239754e3a97d984a5d0c99')


class NativeFramePaddingLeftRecovery(NativeFramePaddingExtensionRecovery):
    start, end = 0xF53708, 0xF538F8
    padding_fence = (0xF53700, 0xF53900)

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_frame_padding_left.json'),
                         'e4f4b7e2c59ee567f0b7351210310493fbbfb781b6569c4b87cc118ccd2d2796')


class NativeFramePaddingCenterRecovery(NativeFramePaddingExtensionRecovery):
    start, end = 0xF53E1C, 0xF54004
    padding_fence = (0xF53E14, 0xF5400C)

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_frame_padding_center.json'),
                         '6e71cdc4704fc4527ae1ece48c006128ba9dafb9970c5205c5f6b4de7bfcec91')


FRAME_PADDING_EXTENSIONS = (
    NativeFramePaddingRightRecovery, NativeFramePaddingLeftRecovery, NativeFramePaddingCenterRecovery,
)
