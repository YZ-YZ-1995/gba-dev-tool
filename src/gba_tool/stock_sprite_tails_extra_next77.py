"""Reclaim four verified next77 sprite tails without moving the native images."""

from .stock_sprite_tails import MANIFEST, _rows
from .stock_sprite_tails_next53 import StockSpriteTailBatchRecovery


class StockSpriteTailExtraNext77Recovery(StockSpriteTailBatchRecovery):
    @staticmethod
    def rows():
        return _rows(MANIFEST.with_name('stock_sprite_tails_extra_next77.json'),
                     '600a886bdf469da38a29cb25340bdc761bb8929c724abc6174d258a2b690e9b9')
