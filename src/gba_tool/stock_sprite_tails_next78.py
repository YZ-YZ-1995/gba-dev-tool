"""Lossless recovery of four verified native sprite tails for next78."""

from .stock_sprite_tails import MANIFEST, _rows
from .stock_sprite_tails_next53 import StockSpriteTailBatchRecovery


class StockSpriteTailNext78Recovery(StockSpriteTailBatchRecovery):
    @staticmethod
    def rows():
        return _rows(MANIFEST.with_name('stock_sprite_tails_next78.json'),
                     'e442a76bf3b40ede4c2d3e7e68293288c46c70cd2233951c99e938be48f8d2a1')
