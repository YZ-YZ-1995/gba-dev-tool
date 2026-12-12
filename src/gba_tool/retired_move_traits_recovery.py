"""Recover three contiguous native move lists after their pointers relocate."""
import hashlib
import struct
from types import SimpleNamespace

from .native_move_traits import TABLES, _references
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

START, END = 0x1D74204, 0x1D743E4
SHA = '27635a074aa928108aa6ad38c956d2eb0790de77ea15eec46cc982a4b4ff8165'
KINDS = ('sheer_force', 'slicing', 'punching')
SOURCE_REFERENCES = {0x1D5F34C: 0x1D74204, 0x1D5F338: 0x1D74396, 0x1D5F348: 0x1D743BE}
PRECEDING = bytes.fromhex('2c00f2003101a801a701a6019e009402f402ffff')


def _refs(data):
    # Include unaligned words and all three equivalent cartridge mirror banks.
    for bank in (9, 11, 13):
        for high in (0x42, 0x43):
            pattern = bytes((high, 0xD7, bank))
            pos = -1
            while (pos := data.find(pattern, pos + 1)) >= 0:
                if pos:
                    value = struct.unpack_from('<I', data, pos - 1)[0]
                    target = value - (bank - 1) * 0x1000000
                    if START <= target < END:
                        yield pos - 1, target


class RetiredMoveTraitsRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Retired move lists require the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize
        self._plan = None

    def prepare(self):
        if self._plan is None:
            source = self.rom.source
            if (hashlib.sha256(source[START:END]).hexdigest() != SHA
                    or source[START - len(PRECEDING):START] != PRECEDING
                    or dict(_refs(source)) != SOURCE_REFERENCES
                    or any(a < END and START < b for a, b in self.resources._source_intervals())):
                raise RomError('Retired move list source or complete reference set differs')
            self._plan = {'owners': [(START, END)], 'bytes': END - START}
        return self._plan

    @property
    def active(self):
        return any(a <= START and END <= b for a, b in self.rom.recycled_ranges)

    def _check_live_references(self):
        rom = self.rom
        # A newly allocated native list may use this space only through the exact
        # original list-reference slots, which remain validated by NativeMoveTraits.
        allowed = {}
        for _, refs, _ in TABLES.values():
            for site in _references(refs):
                ptr = rom.pointer(site)
                if START <= ptr < END:
                    allowed[site] = ptr
        from .punching_glove import approved_references
        for site, absolute in approved_references(rom).items():
            target = absolute - GBA_BASE
            if START <= target < END:
                allowed[site] = target
        from .legacy_level_batch import approved_references as level_references
        from .native_next103_species import FIRST_ID, grown_layout
        level_words = level_references(rom, self.adapter)
        for site, absolute in level_words.items():
            target = absolute - GBA_BASE
            if START <= target < END:
                allowed[site] = target
        grown = grown_layout(rom)
        if grown is not None:
            table = grown['level_up']
            # Next103 retains the old directory for exact legacy ownership
            # proofs. Compare each potential incoming word to its live copy.
            for site, absolute in level_words.items():
                target = absolute - GBA_BASE
                old = 0xFCFAC0 + site - table
                if START <= target < END and rom.pointer(old) == target:
                    allowed[old] = target
            for ident in range(FIRST_ID, self.adapter.species_count):
                method, _, donor, _ = struct.unpack('<4H', rom.read(grown['evolutions'] + ident * 40, 8))
                absolute = level_words.get(table + donor * 4)
                if method == 0xFF and absolute is not None:
                    target = absolute - GBA_BASE
                    cell = table + ident * 4
                    if START <= target < END and rom.pointer(cell) == target:
                        allowed[cell] = target
        from .coin_shop import SITES, validate as validate_shop
        shop = SimpleNamespace(rom=rom, adapter=self.adapter, item_addition=self.adapter.item_addition)
        if not validate_shop(shop):
            for site, _, _ in SITES:
                target = rom.pointer(site + 1)
                if START <= target < END:
                    allowed[site + 1] = target
        for site, target in _refs(rom.data):
            if allowed.get(site) != target:
                raise RomError(f'Retired move lists have an unreviewed live reference at {site:X}')

    def apply(self):
        plan = self.prepare()
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        rom = self.rom
        if (rom.read(START, END - START) != rom.source[START:END]
                or rom.read(START - len(PRECEDING), len(PRECEDING)) != PRECEDING
                or any(START <= rom.pointer(site) < END for site in SOURCE_REFERENCES)
                or any(a < END and START < b for a, b in rom.allocations)):
            raise RomError('Move lists are not safely relocated')
        self._check_live_references()
        with rom.transaction('Recover relocated native move trait lists'):
            self._authorize(START, END)
            rom.recycle(START, END)
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            self._check_live_references()
        except (RomError, ValueError, struct.error) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
