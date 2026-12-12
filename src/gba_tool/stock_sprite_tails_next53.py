"""The second set of source-closed stock LZ battle sprite tails."""

from .stock_sprite_tails import MANIFEST, StockSpriteTailRecovery, _rows


MANIFEST = MANIFEST.with_name('stock_sprite_tails_next53.json')
MANIFEST_SHA256 = 'c26f02e2e21e98c17b803a778a5b65ec9a9994d61567ec95441aa92f80bf87db'


class StockSpriteTailBatchRecovery(StockSpriteTailRecovery):
    @staticmethod
    def rows():
        return _rows(MANIFEST,MANIFEST_SHA256)

    @classmethod
    def owns(cls, kind, species):
        return any((row['kind'],row['species'])==(kind,species) for row in cls.rows())
