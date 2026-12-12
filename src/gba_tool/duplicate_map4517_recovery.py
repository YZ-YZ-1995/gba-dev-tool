"""Reuse an identical native map layout and recover its duplicate bytes."""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .word_scan import rom_range_words

START, END, ORIGINAL, POINTER = 0x4517C0, 0x451C22, 0x430D30, 0x451C30
BLOCK_SHA = '7e4dd359095084087037e695741d2b76f896c19e701df58a0ccabf85cc350521'
ORIGINS = (
    (0xFA3A20, 0xFA5490, 'f884b9fcfd9cde5644f04db7ccab960285644918d0a1aa6b8ca2a47547275f4a', 16384),
    (0x14D9740, 0x14D9762, '8fc096ff4cade0f18e89dc9eee0022c8bfb251e5549811b438708978f5f8da7d', 32),
)
FALSE_SITES = (0xFA44B9, 0x14D9750)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _refs(data):
    yield from rom_range_words(data, START, END)


class DuplicateMap4517Recovery:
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
                or struct.unpack_from('<II', source, 0x451C24) != (17, 33)
                or struct.unpack_from('<II', source, 0x431194) != (17, 33)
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
        # Previous LZ stream ends immediately before this stream's alignment padding.
        decoded, consumed = _decode_lz77(source[0xFA31E0:0xFA3A20], 0x10000, allow_overrun=True)
        if (len(decoded) != 7680 or 0xFA31E0 + consumed != 0xFA3A1F
                or source[0xFA3A1F:0xFA3A20] != b'\0'
                or struct.unpack_from('<I', source, 0x1BFF2C)[0] != GBA_BASE + 0xFA31E0):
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
            from .relocate_level1212 import approved_reference
            expected.update(approved_reference(rom, self.adapter))
            from .relocate_ruin_learnsets import approved_references
            expected.update(approved_references(rom, self.adapter))
            from .compressed_static_icons import approved_references
            expected.update(approved_references(rom, self.adapter, START, END))
            from .lossless_sprite_tail_batch import approved_references as image_references
            expected.update(image_references(rom, START, END))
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
                or struct.unpack('<II', rom.read(0x451C24, 8)) != (17, 33)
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
                    or struct.unpack('<II', self.rom.read(0x451C24, 8)) != (17, 33)
                    or _sha(self.rom.read(ORIGINAL, END - START)) != BLOCK_SHA):
                raise RomError('Duplicate map pointer or canonical map differs')
            self._reference_check(True)
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
