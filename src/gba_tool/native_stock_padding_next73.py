"""Additional verified stock map padding on next72."""

from .native_stock_padding_next64 import _Next64MapEventPadding


class NativeMapEventPadding9EBE60Recovery(_Next64MapEventPadding):
    start, end = 0x9EBE60, 0x9EBFF0
    manifest_sha256 = '33f576ff74bb6f570775573c28daa24b95537ae8f40fe51a1775083209f48514'


class NativeMapEventPadding9EC100Recovery(_Next64MapEventPadding):
    start, end = 0x9EC100, 0x9EC318
    manifest_sha256 = 'db5b49a38b48a20032d35e422d5fb3de97bd78adfb6a90b51c2fa6052624abd9'


class NativeMapEventPadding9F3AECRecovery(_Next64MapEventPadding):
    start, end = 0x9F3AEC, 0x9F3D28
    manifest_sha256 = '20e2c778fa263e9fb20bd3976da3b818e4c6bf9bfaa78d0961d3ac018744d08a'


class NativeMapEventPaddingA438BCRecovery(_Next64MapEventPadding):
    start, end = 0xA438BC, 0xA43A90
    manifest_sha256 = 'e2d0ea912c3819ae3fb9996cc75d212b22a97bc0c0ea246f3ac67d3f548f421b'


class NativeMapEventPaddingA46358Recovery(_Next64MapEventPadding):
    start, end = 0xA46358, 0xA46538
    manifest_sha256 = 'cf5f3f0af956bb71f22d0ca139ddbc65771099f00b6c9958e8c39777e0f723d7'


class NativeMapEventPaddingA49FC0Recovery(_Next64MapEventPadding):
    start, end = 0xA49FC0, 0xA4A194
    manifest_sha256 = '4aa2c278cd16d5fb281b96477e8ea718a490c375749df403d0c7384bffd0fc00'


class NativeMapEventPaddingA69E14Recovery(_Next64MapEventPadding):
    start, end = 0xA69E14, 0xA6A0F4
    manifest_sha256 = '5b5205a2e7c3f8ac84a2537e78cd76e2071452463c49794774f8b5752bb6aa9f'


class NativeMapEventPaddingA6CD08Recovery(_Next64MapEventPadding):
    start, end = 0xA6CD08, 0xA6CF08
    manifest_sha256 = '33413920a2bb0994ed2df1ef5ff33a5be10dcd70cb045490fb830735a5c2df70'


class NativeMapEventPaddingA6EB0CRecovery(_Next64MapEventPadding):
    start, end = 0xA6EB0C, 0xA6ED68
    manifest_sha256 = 'cf6e26835c8dbdffdb047a759281793733a00371000082108fe3869afbc5665e'


class NativeMapEventPaddingA6EE10Recovery(_Next64MapEventPadding):
    start, end = 0xA6EE10, 0xA6F000
    manifest_sha256 = 'c503de8e3b8411c3cfc84881a5c75ee9f5f430f99b79dcc516a135714496666b'


class NativeMapEventPaddingA71578Recovery(_Next64MapEventPadding):
    start, end = 0xA71578, 0xA716F4
    manifest_sha256 = '14adab5a569f3ff6061238c0669f1cae9c5bee27a429a04f57f20e8085501c11'


class NativeMapEventPaddingA7170CRecovery(_Next64MapEventPadding):
    start, end = 0xA7170C, 0xA71900
    manifest_sha256 = '7dd9acc4d8b1bcfd814dcb14e9dd1edf5c666822ca0abd0caf18afd44dc85cfd'


class NativeMapEventPaddingA7225CRecovery(_Next64MapEventPadding):
    start, end = 0xA7225C, 0xA72444
    manifest_sha256 = '938fe86389f8c915e1ed329a21393c93d0ee1278fa412886f0601eb9b9c8de02'


NEXT73_STOCK_PADDING = (
    NativeMapEventPadding9EBE60Recovery, NativeMapEventPadding9EC100Recovery,
    NativeMapEventPadding9F3AECRecovery, NativeMapEventPaddingA438BCRecovery,
    NativeMapEventPaddingA46358Recovery, NativeMapEventPaddingA49FC0Recovery,
    NativeMapEventPaddingA69E14Recovery, NativeMapEventPaddingA6CD08Recovery,
    NativeMapEventPaddingA6EB0CRecovery, NativeMapEventPaddingA6EE10Recovery,
    NativeMapEventPaddingA71578Recovery, NativeMapEventPaddingA7170CRecovery,
    NativeMapEventPaddingA7225CRecovery,
)
