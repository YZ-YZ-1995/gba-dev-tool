"""Reuse an identical native map layout and recover its duplicate bytes."""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .word_scan import rom_range_words

START, END, ORIGINAL, POINTER = 0x4270A0, 0x427150, 0xA08220, 0x42715C
LAYOUT, ORIGINAL_LAYOUT = 0x427150, 0xA082D0
BLOCK_SHA = '50deb49ef212cc13b10167c264e9b7621230fc819aff97a777ad252d96a05a9f'


def _refs(data):
    yield from rom_range_words(data, START, END)


class DuplicateMap4270Recovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Duplicate map requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize
        self._plan = None

    def prepare(self):
        if self._plan is not None:
            return self._plan
        source = self.rom.source
        if (hashlib.sha256(source[START:END]).hexdigest() != BLOCK_SHA
                or source[START:END] != source[ORIGINAL:ORIGINAL + END - START]
                or struct.unpack_from('<II', source, LAYOUT) != (11, 8)
                or struct.unpack_from('<II', source, ORIGINAL_LAYOUT) != (11, 8)
                or struct.unpack_from('<I', source, POINTER)[0] != GBA_BASE + START
                or struct.unpack_from('<I', source, ORIGINAL_LAYOUT + 12)[0] != GBA_BASE + ORIGINAL
                or any(a < END and START < b for a, b in self.resources._source_intervals())):
            raise RomError('Duplicate map source, image ownership, or original pointer differs')
        if dict(_refs(source)) != {POINTER: GBA_BASE + START}:
            raise RomError('Duplicate map has an unreviewed source mirror reference')
        self._plan = {'owners': [(START, END), (POINTER, POINTER + 4)], 'bytes': END - START}
        return self._plan

    @property
    def active(self):
        return any(a <= START and END <= b for a, b in self.rom.recycled_ranges)

    def _reference_check(self, changed):
        rom = self.rom
        expected = {} if changed else {POINTER: GBA_BASE + START}
        if changed:
            from .native_zero_to_hero import approved_references
            expected.update(approved_references(rom))
        for site, value in _refs(rom.data):
            if expected.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Duplicate map has an unreviewed live mirror reference at {site:X}')

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        if (rom.read(START, END - START) != rom.source[START:END]
                or rom.read(ORIGINAL, END - START) != rom.source[ORIGINAL:ORIGINAL + END - START]
                or struct.unpack('<II', rom.read(LAYOUT, 8)) != (11, 8)
                or struct.unpack('<II', rom.read(ORIGINAL_LAYOUT, 8)) != (11, 8)
                or rom.pointer(POINTER) != START
                or any(a < END and START < b for a, b in rom.allocations)):
            raise RomError('Duplicate map, canonical map, or pointer was edited')
        self._reference_check(False)
        with rom.transaction('Reuse identical original map layout'):
            self._authorize(START, END)
            self._authorize(POINTER, POINTER + 4)
            rom.write_pointer(POINTER, ORIGINAL)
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
            if (self.rom.pointer(POINTER) != ORIGINAL
                    or struct.unpack('<II', self.rom.read(LAYOUT, 8)) != (11, 8)
                    or struct.unpack('<II', self.rom.read(ORIGINAL_LAYOUT, 8)) != (11, 8)
                    or hashlib.sha256(self.rom.read(ORIGINAL, END - START)).hexdigest() != BLOCK_SHA):
                raise RomError('Duplicate map pointer or canonical map differs')
            self._reference_check(True)
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
