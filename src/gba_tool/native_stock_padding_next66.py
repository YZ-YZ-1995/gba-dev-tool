"""Verified map event padding on the next65 ROM."""

from .native_stock_padding_next64 import _Next64MapEventPadding


class NativeMapEventPaddingA66FC8Recovery(_Next64MapEventPadding):
    start, end = 0xA66FC8, 0xA6772C
    manifest_sha256 = '5ed51242d81549dba453ba8480a8331293bf2205d03d5bbd6bb995c50135219e'


class NativeMapEventPaddingA67894Recovery(_Next64MapEventPadding):
    start, end = 0xA67894, 0xA67DAC
    manifest_sha256 = 'e26fa90657529cfc3df9c86971a5c281a46ea8af121b5bb457c6b53f05bdb6a9'


class NativeMapEventPaddingA67DC0Recovery(_Next64MapEventPadding):
    start, end = 0xA67DC0, 0xA68704
    manifest_sha256 = 'c3e195034db4e6ae26a306943bf202abe7483306fd963dcd86e66f582335dc0f'


class NativeMapEventPaddingA688A4Recovery(_Next64MapEventPadding):
    start, end = 0xA688A4, 0xA68F08
    manifest_sha256 = '5927ea7131b0d09d8bffc9877aced33067361499e641a15356811eb2731a7d30'


class NativeMapEventPaddingA68F1CRecovery(_Next64MapEventPadding):
    start, end = 0xA68F1C, 0xA694F8
    manifest_sha256 = '66bb086719f246e26977bceb8f30882dc6f3bfd78392e64b8af60e46b7ec8880'


class NativeMapEventPaddingA69A0CRecovery(_Next64MapEventPadding):
    start, end = 0xA69A0C, 0xA69E00
    manifest_sha256 = '1e986e1e692c93c57b3f69b9418d1ef559fceb000676c8f58dae45d26e0405d8'


NEXT66_STOCK_PADDING = (
    NativeMapEventPaddingA66FC8Recovery, NativeMapEventPaddingA67894Recovery,
    NativeMapEventPaddingA67DC0Recovery, NativeMapEventPaddingA688A4Recovery,
    NativeMapEventPaddingA68F1CRecovery, NativeMapEventPaddingA69A0CRecovery,
)
