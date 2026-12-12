"""Reuse an identical native map layout and recover its duplicate bytes."""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .word_scan import rom_range_words

START, END, ORIGINAL, POINTER = 0xAEEC54, 0xAEEE94, 0xAEEF00, 0xAEEEA0
BLOCK_SHA = '5362b32927deb9963b2d1f4f659fe7820367a158e11c3a26660bea8e905bef53'
ORIGINS = (
    (0xE028C8, 0xE049E4, 'a06b118ff0f553b36cd025573c20310da8599dcc2b8b910f54b5cf1d28913a06', 15744),
    (0x1240114, 0x12409D9, 'ba9d0b09bffd64124c0d7a57a07a993f5fbfaf7c7994fe2e6dfdafad16f6ecbf', 4096),
)
FALSE_SITES = (0xE03636, 0x1240948)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _refs(data):
    yield from rom_range_words(data, START, END)


class DuplicateMapaeecRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Duplicate map requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize
        self._plan = None

    def prepare(self):
        if self._plan is not None:
            return self._plan
        source = self.rom.source
        if (_sha(source[START:END]) != BLOCK_SHA
                or source[START:END] != source[ORIGINAL:ORIGINAL + END - START]
                or struct.unpack_from('<II', source, 0xAEEE94) != (18, 16)
                or struct.unpack_from('<II', source, 0xAEF140) != (18, 16)
                or struct.unpack_from('<I', source, POINTER)[0] != GBA_BASE + START
                or any(a < END and START < b for a, b in self.resources._source_intervals())):
            raise RomError('Duplicate map source, image ownership, or original pointer differs')
        expected = {POINTER: GBA_BASE + START}
        expected.update({site: struct.unpack_from('<I', source, site)[0] for site in FALSE_SITES})
        if dict(_refs(source)) != expected:
            raise RomError('Duplicate map has an unreviewed source mirror reference')
        for start, end, digest, size in ORIGINS:
            blob = source[start:end]
            decoded, consumed = _decode_lz77(blob, 0x10000, allow_overrun=True)
            if _sha(blob) != digest or consumed != len(blob) or len(decoded) != size:
                raise RomError('Duplicate map reference LZ origin differs')
        for site, (start, end, _, _), cell in zip(FALSE_SITES, ORIGINS, (0x3DFDA0, 0xF211B8)):
            if not start <= site < site + 4 <= end or struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start:
                raise RomError('Duplicate map reference LZ chain differs')
        self._plan = {'owners': [(START, END), (POINTER, POINTER + 4)], 'bytes': END - START}
        return self._plan

    @property
    def active(self):
        return any(a <= START and END <= b for a, b in self.rom.recycled_ranges)

    def _reference_check(self, changed):
        rom = self.rom
        expected = {site: struct.unpack_from('<I', rom.source, site)[0] for site in FALSE_SITES}
        if not changed:
            expected[POINTER] = GBA_BASE + START
        else:
            from .loaded_dice import code_reference, TARGET
            site = code_reference(rom)
            if site is not None:
                expected[site] = GBA_BASE + TARGET + 1
            from .compressed_static_icons import approved_references
            expected.update(approved_references(rom, self.adapter, START, END))
            from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
            for species in range(SOURCE_COUNT, self.adapter.species_count):
                cell = self.resources._pointer_at(species, 'icon')
                value = struct.unpack('<I', rom.read(cell, 4))[0]
                if MIRROR_BASE + START <= value < MIRROR_BASE + END:
                    target = icon_offset(rom, species, value)
                    if target + 512 > END:
                        raise RomError('Static icon exceeds the recovered map block')
                    expected[cell] = value
            from .next103_mega_validation import legacy_pointer_copies
            expected.update(legacy_pointer_copies(rom, expected))
        for site, value in _refs(rom.data):
            if expected.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Duplicate map has an unreviewed live mirror reference at {site:X}')
        for start, end, digest, _ in ORIGINS:
            if _sha(rom.read(start, end - start)) != digest:
                raise RomError('Duplicate map reference LZ origin changed')

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        if (rom.read(START, END - START) != rom.source[START:END]
                or rom.read(ORIGINAL, END - START) != rom.source[ORIGINAL:ORIGINAL + END - START]
                or struct.unpack('<II', rom.read(0xAEEE94, 8)) != (18, 16)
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
                    or struct.unpack('<II', self.rom.read(0xAEEE94, 8)) != (18, 16)
                    or _sha(self.rom.read(ORIGINAL, END - START)) != BLOCK_SHA):
                raise RomError('Duplicate map pointer or canonical map differs')
            self._reference_check(True)
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
