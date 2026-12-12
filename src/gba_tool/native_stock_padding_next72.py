"""Verified unused stock map sections around next71."""

from .native_stock_padding_next64 import _Next64MapEventPadding


class NativeMapEventPadding9D6674Recovery(_Next64MapEventPadding):
    start, end = 0x9D6674, 0x9D6A08
    manifest_sha256 = '610ab0e08e37feb5b90a7de07128b1363d641843964ff92eca844fbef773fac8'


class NativeMapEventPaddingA3E55CRecovery(_Next64MapEventPadding):
    start, end = 0xA3E55C, 0xA3E7F4
    manifest_sha256 = '6cdb364d50b73fb82d4c7804aa7a4b15545eaf6c17ebfb00e189ffe03527c7d2'


class NativeMapEventPaddingA3E80CRecovery(_Next64MapEventPadding):
    start, end = 0xA3E80C, 0xA3E9F8
    manifest_sha256 = '831a873ea9932f6875f6194766cfa4c1415eb5151d7f2404fc0c42b60232a1bc'


class NativeMapEventPaddingA4A2BCRecovery(_Next64MapEventPadding):
    start, end = 0xA4A2BC, 0xA4A4A8
    manifest_sha256 = '971a62f91a6e89479790f0629e0fb7b07fa10bc2d19d01a2885123a1e3f79333'


class NativeMapEventPaddingA4FBF8Recovery(_Next64MapEventPadding):
    start, end = 0xA4FBF8, 0xA4FFF4
    manifest_sha256 = '3b7140ecd19d362b6aea0d6710329214721f71f36b60666758fb8e6552714d62'


class NativeMapEventPaddingA5F170Recovery(_Next64MapEventPadding):
    start, end = 0xA5F170, 0xA5F740
    manifest_sha256 = 'fa0d8797922ce14b7f6f328c872d7a63b8f487294cabc40c80928b5ada8595f4'


class NativeMapEventPaddingA71E28Recovery(_Next64MapEventPadding):
    start, end = 0xA71E28, 0xA71FFC
    manifest_sha256 = '8718c9f0348336c59de67d93b206b25b63265ea2611f895a6b7d5175f2507e25'


class NativeMapEventPaddingA725A4Recovery(_Next64MapEventPadding):
    start, end = 0xA725A4, 0xA728C8
    manifest_sha256 = 'c9356412f68bcc21348bb9c8f8e2a6a3a34267247071a369b386aaa720c02888'


class NativeMapEventPaddingA73B5CRecovery(_Next64MapEventPadding):
    start, end = 0xA73B5C, 0xA73D88
    manifest_sha256 = '6ea76668344fa1b4f6ef678ebc8c10f138d462d1cf0439db140bc9f08277772c'


class NativeMapEventPaddingA73F3CRecovery(_Next64MapEventPadding):
    start, end = 0xA73F3C, 0xA74144
    manifest_sha256 = 'ef29482198371d2c098db09720e4162da4d1225e66add764b26317a6965bf22e'


class NativeMapEventPaddingA7428CRecovery(_Next64MapEventPadding):
    start, end = 0xA7428C, 0xA744EC
    manifest_sha256 = 'ae63f300d634fd88b20ffa2e942b49965deac812673371b3a4ad8da37f7e6e39'


class NativeMapEventPaddingA74504Recovery(_Next64MapEventPadding):
    start, end = 0xA74504, 0xA7477C
    manifest_sha256 = '318638fef2cc2a36ab0e02020b61ee59e8ee8b3b02677c4fae4b7f17bfc7963b'


NEXT72_STOCK_PADDING = (
    NativeMapEventPadding9D6674Recovery, NativeMapEventPaddingA3E55CRecovery,
    NativeMapEventPaddingA3E80CRecovery, NativeMapEventPaddingA4A2BCRecovery,
    NativeMapEventPaddingA4FBF8Recovery, NativeMapEventPaddingA5F170Recovery,
    NativeMapEventPaddingA71E28Recovery, NativeMapEventPaddingA725A4Recovery,
    NativeMapEventPaddingA73B5CRecovery, NativeMapEventPaddingA73F3CRecovery,
    NativeMapEventPaddingA7428CRecovery, NativeMapEventPaddingA74504Recovery,
)
