"""Recover ten more source-closed stock LZ sprite tails."""

from .stock_sprite_tails import MANIFEST, _rows
from .stock_sprite_tails_next53 import StockSpriteTailBatchRecovery


class StockSpriteTailSupplementRecovery(StockSpriteTailBatchRecovery):
    @staticmethod
    def rows():
        return _rows(MANIFEST.with_name('stock_sprite_tails_next55.json'),
                     '502c88280602569a40ea3897466cea0caf788036714cac0a23d6248727b6df74')
