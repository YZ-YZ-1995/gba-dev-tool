"""Reclaim reviewed stock map padding on the exact next85 release."""

from .native_stock_padding_next80 import NativeMapEventPaddingNext80Recovery, _manifest, DATA as NEXT80_DATA


DATA = NEXT80_DATA.with_name('native_map_event_padding_next86.json')
DATA_SHA256 = 'a632417e4b6922ad62484759908a1de69827436937ba3e1364bbb8a510ffc2ea'


class NativeMapEventPaddingNext86Recovery(NativeMapEventPaddingNext80Recovery):
    release = 'Next86'
    baseline = 'next85'

    @staticmethod
    def manifest():
        return _manifest(DATA, DATA_SHA256)
