"""Still-unused windows in the previously verified stock map padding."""

from .native_stock_padding_next64 import _Next64MapEventPadding


class NativeMapEventPadding9F89BCRecovery(_Next64MapEventPadding):
    start, end = 0x9F89BC, 0x9F9168
    manifest_sha256 = '77511fac43f3c1417b9dce2ddfa3b360f1441600a2333388061b4c908c79093f'


class NativeMapEventPadding9F95F4Recovery(_Next64MapEventPadding):
    start, end = 0x9F95F4, 0x9F978C
    manifest_sha256 = '501568e2cf94ce094f5f8aa892e10ca7d1042dd1d611ccb83c9cfb983c7133c2'


class NativeMapEventPaddingA76434Recovery(_Next64MapEventPadding):
    start, end = 0xA76434, 0xA765F0
    manifest_sha256 = '397ebc6502f16122e9e7df703e4c742cb1be6524fb7ff023f5743bc79fb047b0'


class NativeMapEventPaddingA7677CRecovery(_Next64MapEventPadding):
    start, end = 0xA7677C, 0xA769F0
    manifest_sha256 = 'f9cac5db3656155cdeaedb9a54b0235ebafee8fb3f18a6650358447b176b86c4'


class NativeMapEventPaddingA76E18Recovery(_Next64MapEventPadding):
    start, end = 0xA76E18, 0xA76FF0
    manifest_sha256 = 'b667444232cb3203df53592af0d46cffc1f9bf5bac2030265ea61b495e6f635d'


class NativeMapEventPaddingA77120Recovery(_Next64MapEventPadding):
    start, end = 0xA77120, 0xA77370
    manifest_sha256 = 'd7ee29ffe103f8a9d18fbfc555f57315c2251a0fdfc5357915e66ce5309a4272'


class NativeMapEventPaddingA7742CRecovery(_Next64MapEventPadding):
    start, end = 0xA7742C, 0xA77634
    manifest_sha256 = '974324eaa54cfcfb06dcd35406dcc700ef9f632748bf0ad38552d8b66b4c5b10'


class NativeMapEventPaddingA77ABCRecovery(_Next64MapEventPadding):
    start, end = 0xA77ABC, 0xA77D28
    manifest_sha256 = '45f64bb372c3ac3870352be9d475be215564f2156d08a1b0edf56abe11001233'


class NativeMapEventPaddingA77D4CRecovery(_Next64MapEventPadding):
    start, end = 0xA77D4C, 0xA77FEC
    manifest_sha256 = 'c2d7cffd9eb22cb26a74d541bc2fececd5566269c96db6320c88fa8e2a596a75'


NEXT70_STOCK_PADDING = (
    NativeMapEventPadding9F89BCRecovery, NativeMapEventPadding9F95F4Recovery,
    NativeMapEventPaddingA76434Recovery, NativeMapEventPaddingA7677CRecovery,
    NativeMapEventPaddingA76E18Recovery, NativeMapEventPaddingA77120Recovery,
    NativeMapEventPaddingA7742CRecovery, NativeMapEventPaddingA77ABCRecovery,
    NativeMapEventPaddingA77D4CRecovery,
)
