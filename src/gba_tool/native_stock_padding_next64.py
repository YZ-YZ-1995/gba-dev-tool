"""Verified map event padding on the next63 ROM."""

from .native_map_event_padding import NativeMapEventPaddingRecovery
from .native_shorter_lz_tail import MANIFEST, _manifest


class _Next64MapEventPadding(NativeMapEventPaddingRecovery):
    @classmethod
    def manifest(cls):
        return _manifest(MANIFEST.with_name(f'native_map_event_padding_{cls.start:06x}.json'),
                         cls.manifest_sha256)


class NativeMapEventPadding9C2910Recovery(_Next64MapEventPadding):
    start, end = 0x9C2910, 0x9C3040
    manifest_sha256 = 'b3edb09f246b073c5ab71dbec5c2043eb3bedd3c4b4c367f0725fae70f675084'


class NativeMapEventPadding9C39A0Recovery(_Next64MapEventPadding):
    start, end = 0x9C39A0, 0x9C4138
    manifest_sha256 = '12410464069cca1725f75ad141b79a27fcd1887ebf7b0fef139312db4ba20b70'


class NativeMapEventPadding9C4154Recovery(_Next64MapEventPadding):
    start, end = 0x9C4154, 0x9C46A4
    manifest_sha256 = 'e0b09f2c395edde58801126bfb57343b8cf6c9a9273169408e9466bf567bba3a'


class NativeMapEventPadding9EC330Recovery(_Next64MapEventPadding):
    start, end = 0x9EC330, 0x9EC710
    manifest_sha256 = 'f0522d3614a86d4b16377aabf667c5c6a8e337d4b6f136f2c0256cc7908460e6'


class NativeMapEventPadding9EC72CRecovery(_Next64MapEventPadding):
    start, end = 0x9EC72C, 0x9ECE18
    manifest_sha256 = '50eee50adfd4da50df117a7320850a127c9bc365dd9a7dcdd06fc7bd2da2e795'


NEXT64_STOCK_PADDING = (NativeMapEventPadding9C2910Recovery, NativeMapEventPadding9C39A0Recovery,
                        NativeMapEventPadding9C4154Recovery, NativeMapEventPadding9EC330Recovery,
                        NativeMapEventPadding9EC72CRecovery)
