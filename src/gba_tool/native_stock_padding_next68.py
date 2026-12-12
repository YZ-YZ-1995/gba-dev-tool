"""Verified map event padding on the next67 ROM."""

from .native_stock_padding_next64 import _Next64MapEventPadding


class NativeMapEventPadding9C3514Recovery(_Next64MapEventPadding):
    start, end = 0x9C3514, 0x9C3988
    manifest_sha256 = '334d6dca8e45075ea5ba17ab8981eb5429a8422707222d3a631b079425836465'


class NativeMapEventPaddingA6C71CRecovery(_Next64MapEventPadding):
    start, end = 0xA6C71C, 0xA6CCF4
    manifest_sha256 = '35a55fd4c78706332b02f20d0140321850bf1ce0419df182a7b30a05c6de5b1c'


class NativeMapEventPaddingA6DC14Recovery(_Next64MapEventPadding):
    start, end = 0xA6DC14, 0xA6E710
    manifest_sha256 = '761c59e7f22ddf1da9e49c13ec4427549c35dd793277c10140826d9098990899'


class NativeMapEventPaddingA6E724Recovery(_Next64MapEventPadding):
    start, end = 0xA6E724, 0xA6EAF8
    manifest_sha256 = 'b319fe20390c6f040baa7bf14f4c215c7cb43c92a1a96fdcda50b07205518682'


class NativeMapEventPaddingA76A0CRecovery(_Next64MapEventPadding):
    start, end = 0xA76A0C, 0xA76DB0
    manifest_sha256 = '6e66fa0156cbe95f83616ba427cd41aeeeabae4a6c9dc29ebb6b088648f9a87a'


NEXT68_STOCK_PADDING = (
    NativeMapEventPadding9C3514Recovery, NativeMapEventPaddingA6C71CRecovery,
    NativeMapEventPaddingA6DC14Recovery, NativeMapEventPaddingA6E724Recovery,
    NativeMapEventPaddingA76A0CRecovery,
)
