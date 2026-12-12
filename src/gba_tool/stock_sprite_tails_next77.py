"""Reclaim reviewed stock battle sprite tails without moving their roots."""

from .rom import RomError
from .stock_sprite_tails import MANIFEST, _rows
from .stock_sprite_tails_next53 import StockSpriteTailBatchRecovery


class StockSpriteTailNext77Recovery(StockSpriteTailBatchRecovery):
    @staticmethod
    def rows():
        return _rows(MANIFEST.with_name('stock_sprite_tails_next77.json'),
                     '6e921c8115a0aea8bccaef098d9fbb84f4d71b545ce5ca469090d07c35d2efce')

    @classmethod
    def owns(cls, kind, species):
        return any(
            row['kind'] == kind and (row['species'] == species
                                     or any(alias['species'] == species for alias in row.get('live_aliases', ())))
            for row in cls.rows()
        )

    def _live(self, row):
        cell = super()._live(row)
        from .native_next103_species import grown_layout
        layout = grown_layout(self.rom)
        for alias in row.get('live_aliases', ()):
            target = self.resources._pointer_at(alias['species'], row['kind'])
            old = alias['cell']
            moved = (
                layout is not None
                and self.rom.pointer(old) == self.rom.pointer(cell)
                and self.rom.read(target, 8) == self.rom.read(old, 8)
            )
            if target != old and not moved:
                raise RomError('Shared stock sprite native pointer cell differs')
        return cell
