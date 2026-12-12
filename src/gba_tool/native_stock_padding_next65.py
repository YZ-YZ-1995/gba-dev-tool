"""Verified map event padding on the next64 ROM."""

from .native_stock_padding_next64 import _Next64MapEventPadding


class NativeMapEventPaddingA74798Recovery(_Next64MapEventPadding):
    start, end = 0xA74798, 0xA75004
    manifest_sha256 = '34c67595fc5a5c01c96c16710f40bf3679e6cff34e377eb37bdec4f41bfccf74'


class NativeMapEventPaddingA75054Recovery(_Next64MapEventPadding):
    start, end = 0xA75054, 0xA754F4
    manifest_sha256 = 'c3a439f6fa24c257c1136d35a119639d429c14b2bf41cd442943e4c8c11d3a11'


class NativeMapEventPaddingA7584CRecovery(_Next64MapEventPadding):
    start, end = 0xA7584C, 0xA763F0
    manifest_sha256 = '22106fef554c14204af48f76e1bc3de469b7d109a7e19d794565eba0b945fc7b'


NEXT65_STOCK_PADDING = (NativeMapEventPaddingA74798Recovery, NativeMapEventPaddingA75054Recovery,
                        NativeMapEventPaddingA7584CRecovery)
