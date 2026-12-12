"""Recover two independently verified duplicate map blocks."""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


class _DuplicateMap:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Duplicate map requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize
        self._plan = None

    def _refs(self, data):
        for high in (8, 10, 12):
            pos = -1
            while (pos := data.find(bytes((high,)), pos + 1)) >= 0:
                if pos >= 3:
                    value = int.from_bytes(data[pos - 3:pos + 1], 'little')
                    if self.start <= ((value - GBA_BASE) & 0x1FFFFFF) < self.end:
                        yield pos - 3, value

    def prepare(self):
        if self._plan is not None:
            return self._plan
        source = self.rom.source
        if (hashlib.sha256(source[self.start:self.end]).hexdigest() != self.block_sha
                or source[self.start:self.end] != source[self.original:self.original + self.end - self.start]
                or struct.unpack_from('<II', source, self.end) != (14, 9)
                or struct.unpack_from('<II', source, self.original + self.end - self.start) != (14, 9)
                or struct.unpack_from('<I', source, self.pointer)[0] != GBA_BASE + self.start
                or struct.unpack_from('<I', source, self.original + self.end - self.start + 12)[0] != GBA_BASE + self.original
                or any(a < self.end and self.start < b for a, b in self.resources._source_intervals())):
            raise RomError('Duplicate map source, image ownership, or original pointer differs')
        if dict(self._refs(source)) != {self.pointer: GBA_BASE + self.start}:
            raise RomError('Duplicate map has an unreviewed source mirror reference')
        self._plan = {'owners': [(self.start, self.end), (self.pointer, self.pointer + 4)],
                      'bytes': self.end - self.start}
        return self._plan

    @property
    def active(self):
        return any(a <= self.start and self.end <= b for a, b in self.rom.recycled_ranges)

    def _reference_check(self, changed):
        rom = self.rom
        expected = {} if changed else {self.pointer: GBA_BASE + self.start}
        if changed and self.start == 0xA54584:
            from .relocate_ruin_learnsets import approved_references as learnset_references
            expected.update(learnset_references(rom, self.adapter))
            from .native_spicy_extract import approved_references
            expected.update(approved_references(rom))
            from .native_population_bomb import approved_references as population_references
            expected.update(population_references(rom))
            from .next103_mega_validation import legacy_pointer_copies
            expected.update(legacy_pointer_copies(rom, expected))
        for site, value in self._refs(rom.data):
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
        length = self.end - self.start
        if (rom.read(self.start, length) != rom.source[self.start:self.end]
                or rom.read(self.original, length) != rom.source[self.original:self.original + length]
                or struct.unpack('<II', rom.read(self.end, 8)) != (14, 9)
                or struct.unpack('<II', rom.read(self.original + length, 8)) != (14, 9)
                or rom.pointer(self.pointer) != self.start
                or any(a < self.end and self.start < b for a, b in rom.allocations)):
            raise RomError('Duplicate map, canonical map, or pointer was edited')
        self._reference_check(False)
        with rom.transaction('Reuse identical original map layout'):
            self._authorize(self.start, self.end)
            self._authorize(self.pointer, self.pointer + 4)
            rom.write_pointer(self.pointer, self.original)
            rom.recycle(self.start, self.end)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            length = self.end - self.start
            if (self.rom.pointer(self.pointer) != self.original
                    or struct.unpack('<II', self.rom.read(self.end, 8)) != (14, 9)
                    or struct.unpack('<II', self.rom.read(self.original + length, 8)) != (14, 9)
                    or hashlib.sha256(self.rom.read(self.original, length)).hexdigest() != self.block_sha):
                raise RomError('Duplicate map pointer or canonical map differs')
            self._reference_check(True)
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []


class DuplicateMapa545Recovery(_DuplicateMap):
    start, end, original, pointer = 0xA54584, 0xA54680, 0xA53984, 0xA5468C
    block_sha = '93a598550475b494a3095cdef46c754c29bf11b9b301f668d51b0770b82a84de'


class DuplicateMapa61fRecovery(_DuplicateMap):
    start, end, original, pointer = 0xA61F3C, 0xA62038, 0xA7C644, 0xA62044
    block_sha = '28f89733d39305ee0ff72c950d72f3229542b156976ed9582dc1fb67e6243474'

    def _reference_check(self, changed):
        if not changed:
            return super()._reference_check(changed)
        from .loaded_dice_special import approved_references
        expected = approved_references(self.rom)
        from .native_population_bomb import approved_references as population_references
        expected.update(population_references(self.rom))
        for site, value in self._refs(self.rom.data):
            if expected.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in self.rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in self.rom.allocations)
            if not dead:
                raise RomError(f'Duplicate map has an unreviewed live mirror reference at {site:X}')


class DuplicateMapa7e7Recovery(_DuplicateMap):
    start, end, original, pointer = 0xA7E708, 0xA7E804, 0xA7C644, 0xA7E810
    block_sha = '28f89733d39305ee0ff72c950d72f3229542b156976ed9582dc1fb67e6243474'

    def _reference_check(self, changed):
        if not changed:
            return super()._reference_check(changed)
        from .toxic_debris import approved_references
        expected = approved_references(self.rom)
        for site, value in self._refs(self.rom.data):
            if expected.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in self.rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in self.rom.allocations)
            if not dead:
                raise RomError(f'Duplicate map has an unreviewed live mirror reference at {site:X}')
