"""Recover five adjacent duplicate native move descriptions."""
import hashlib

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .word_scan import rom_range_words

DONOR, START, END, SIZE = 0x1D2F7C6, 0x1D2F7DC, 0x1D2F84A, 22
MOVE_IDS = tuple(range(869, 874))
TEXT_SHA = hashlib.sha256(bytes.fromhex('0da40c1803790c1b0cd90e5f074a0e5b046d058437ff')).hexdigest()


def _refs(data):
    yield from rom_range_words(data, START, END)


class NearMoveTextRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Move text recovery requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        source = self.rom.source
        donor = source[DONOR:START]
        if (len(donor) != SIZE or hashlib.sha256(donor).hexdigest() != TEXT_SHA
                or donor[-1:] != b'\xff' or source[START:END] != donor * len(MOVE_IDS)):
            raise RomError('Duplicate move description source bytes differ')
        cells = {0x1D2AD00 + (move - 1) * 4: GBA_BASE + START + (move - MOVE_IDS[0]) * SIZE
                 for move in MOVE_IDS}
        if dict(_refs(source)) != cells:
            raise RomError('Move text has an unreviewed original mirror or interior reference')
        spans = list(self.adapter._move_description_source.values())
        spans += list(self.adapter._dex_source.values())
        spans += [span for span in self.adapter.catalogs._source_text.values() if span]
        expected = [(START + i * SIZE, START + (i + 1) * SIZE) for i in range(len(MOVE_IDS))]
        overlaps = [span for span in spans if span[0] < END and START < span[1]]
        if sorted(overlaps) != expected or self.adapter._move_description_source[868] != (DONOR, START):
            raise RomError('Move descriptions overlap another typed text owner')
        if any(a < END and START < b for a, b in self.resources._source_intervals()):
            raise RomError('Move descriptions overlap an original image owner')
        return {'owners': [(START, END)], 'bytes': END - START, 'donor': DONOR, 'moves': MOVE_IDS}

    @property
    def active(self):
        return any(a <= START and END <= b for a, b in self.rom.recycled_ranges)

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            if self.validate():
                raise RomError('Move text recovery is already invalid')
            return plan
        base = self.adapter.move_offset('descriptions')
        cells = {base + (move - 1) * 4: GBA_BASE + START + (move - MOVE_IDS[0]) * SIZE
                 for move in MOVE_IDS}
        if (rom.read(DONOR, SIZE) != rom.source[DONOR:START]
                or rom.read(START, END - START) != rom.source[START:END]
                or any(int.from_bytes(rom.read(site, 4), 'little') != value for site, value in cells.items())):
            raise RomError('Duplicate move descriptions or live table pointers were edited')
        if any(a < END and START < b for a, b in rom.allocations):
            raise RomError('Duplicate move descriptions overlap an existing allocation')
        for site, value in _refs(rom.data):
            if cells.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Move text has an unreviewed live mirror reference at {site:X}')
        with rom.transaction('Recover adjacent duplicate move descriptions'):
            self._authorize(START, END)
            for site in cells:
                rom.write_pointer(site, DONOR)
            rom.recycle(START, END)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            if self.rom.read(DONOR, SIZE) != self.rom.source[DONOR:START]:
                raise RomError('Shared move description changed')
            base = self.adapter.move_offset('descriptions')
            if any(self.rom.pointer(base + (move - 1) * 4) != DONOR for move in MOVE_IDS):
                raise RomError('Shared move description pointer changed')
            # Allocated replacement code is permitted; no text pointer may retain
            # a reference to any byte inside the retired source strings.
            pointers = [base + (move - 1) * 4 for move in range(1, self.adapter.move_count)]
            pointers += list(self.adapter.catalogs.description_pointers())
            pointers += [self.adapter.tables['dex']['offset'] + index * self.adapter.tables['dex']['stride'] + 16
                         for index in range(self.adapter.tables['dex']['count'])]
            if any(START <= self.rom.pointer(site) < END for site in pointers):
                raise RomError('A live description still points into recycled text')
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
