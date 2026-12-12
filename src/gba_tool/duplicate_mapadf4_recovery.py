"""Reuse a byte-identical map and border to retire their original storage."""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .word_scan import rom_range_words

START, END, ORIGINAL = 0xADF494, 0xADF694, 0x42E680
LAYOUT, ORIGINAL_LAYOUT = 0xADF694, 0x42E880
BORDER_POINTER, MAP_POINTER = 0xADF69C, 0xADF6A0
LZ_START, LZ_END, LZ_MATCH = 0xDECA10, 0xDEDE04, 0xDED3E9
BLOCK_SHA = '809ab7515e274bb57f93b30891149e0e8fd2d057e0b2c4c34a0fc5d24030bce2'
LZ_SHA = 'afa4df094a62b85e8f0ebc33e2b28c0b8c7a8860566da51455700e088975cec4'
DECODED_SHA = '2f685014b3ef620ad304019d4768b6e7b645de5ad254af1de0dfa325fc3fee16'


def _refs(data):
    yield from rom_range_words(data, START, END)


def _compressed_evidence(data):
    encoded = data[LZ_START:LZ_END]
    if hashlib.sha256(encoded).hexdigest() != LZ_SHA:
        raise RomError('Reviewed map false-pointer compressed bytes changed')
    decoded, consumed = _decode_lz77(encoded, 0x4000, allow_overrun=True)
    if consumed != len(encoded) or len(decoded) != 0x4000 or hashlib.sha256(decoded).hexdigest() != DECODED_SHA:
        raise RomError('Reviewed map false-pointer decompression differs')
    # The apparent pointer crosses three literal tokens and the next flag byte.
    cursor, size, token_types = 4, 0, {}
    while size < len(decoded):
        token_types[LZ_START + cursor] = 'flag'
        flags = encoded[cursor]
        cursor += 1
        for bit in range(7, -1, -1):
            if size >= len(decoded):
                break
            length = 2 if flags & (1 << bit) else 1
            kind = 'backref' if length == 2 else 'literal'
            for i in range(length):
                token_types[LZ_START + cursor + i] = kind
            size += (encoded[cursor] >> 4) + 3 if length == 2 else 1
            cursor += length
    if [token_types.get(LZ_MATCH + i) for i in range(4)] != ['literal', 'literal', 'literal', 'flag']:
        raise RomError('Reviewed map false-pointer LZ token boundaries differ')


def _teaching_references(rom, adapter):
    from types import SimpleNamespace
    from . import teaching_extra, teaching_legacy
    at, size = teaching_legacy.ADDRESS, teaching_legacy.SIZE
    if (at, at + size) not in rom.allocations:
        return {}
    bundle = struct.unpack('<I', rom.read(0x6E0B8, 4))[0] - GBA_BASE - 257
    pos = teaching_extra.READER.index(struct.pack('<I', 0x09F10400))
    bits = struct.unpack('<I', rom.read(bundle + 104 + pos, 4))[0] - GBA_BASE
    project = SimpleNamespace(rom=rom, adapter=adapter)
    if teaching_extra.validate(project) or teaching_legacy.validate(project, bundle, bits):
        raise RomError('Reviewed legacy teaching validation failed')
    regions = [(at, teaching_legacy._payload(at, bundle)),
               *teaching_legacy.dispatch_regions(project, bundle, bits)]
    result = {}
    for start, expected in regions:
        if rom.read(start, len(expected)) != expected:
            raise RomError('Reviewed legacy teaching bytes differ')
        for index in range(len(expected) - 3):
            value = int.from_bytes(expected[index:index + 4], 'little')
            if expected[index + 3] in (8, 10, 12) and START <= ((value - GBA_BASE) & 0x1FFFFFF) < END:
                result[start + index] = value
    return result


class DuplicateMapadf4Recovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Duplicate map requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize
        self._plan = None

    def prepare(self):
        if self._plan is not None:
            return self._plan
        source = self.rom.source
        _compressed_evidence(source)
        if (hashlib.sha256(source[START:END]).hexdigest() != BLOCK_SHA
                or source[START:END] != source[ORIGINAL:ORIGINAL + END - START]
                or struct.unpack_from('<II', source, LAYOUT) != (18, 14)
                or struct.unpack_from('<II', source, ORIGINAL_LAYOUT) != (18, 14)
                or struct.unpack_from('<II', source, BORDER_POINTER) != (GBA_BASE + START, GBA_BASE + START + 8)
                or struct.unpack_from('<II', source, ORIGINAL_LAYOUT + 8) != (GBA_BASE + ORIGINAL, GBA_BASE + ORIGINAL + 8)
                or any(a < END and START < b for a, b in self.resources._source_intervals())):
            raise RomError('Duplicate map source, image ownership, or pointers differ')
        expected = {BORDER_POINTER: GBA_BASE + START, MAP_POINTER: GBA_BASE + START + 8,
                    LZ_MATCH: GBA_BASE + START + 0x78}
        if dict(_refs(source)) != expected:
            raise RomError('Duplicate map has an unreviewed source mirror reference')
        self._plan = {'owners': [(START, END), (BORDER_POINTER, MAP_POINTER + 4)], 'bytes': END - START}
        return self._plan

    @property
    def active(self):
        return any(a <= START and END <= b for a, b in self.rom.recycled_ranges)

    def _reference_check(self, changed):
        rom = self.rom
        _compressed_evidence(rom.data)
        expected = {LZ_MATCH: GBA_BASE + START + 0x78}
        if not changed:
            expected.update({BORDER_POINTER: GBA_BASE + START, MAP_POINTER: GBA_BASE + START + 8})
        else:
            expected.update(_teaching_references(rom, self.adapter))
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
                or struct.unpack('<II', rom.read(LAYOUT, 8)) != (18, 14)
                or struct.unpack('<II', rom.read(ORIGINAL_LAYOUT, 8)) != (18, 14)
                or rom.pointer(BORDER_POINTER) != START or rom.pointer(MAP_POINTER) != START + 8
                or any(a < END and START < b for a, b in rom.allocations)):
            raise RomError('Duplicate map, canonical map, or pointers were edited')
        self._reference_check(False)
        with rom.transaction('Reuse identical original map and border'):
            self._authorize(START, END)
            self._authorize(BORDER_POINTER, MAP_POINTER + 4)
            rom.write_pointer(BORDER_POINTER, ORIGINAL)
            rom.write_pointer(MAP_POINTER, ORIGINAL + 8)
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
            if (self.rom.pointer(BORDER_POINTER) != ORIGINAL or self.rom.pointer(MAP_POINTER) != ORIGINAL + 8
                    or struct.unpack('<II', self.rom.read(LAYOUT, 8)) != (18, 14)
                    or struct.unpack('<II', self.rom.read(ORIGINAL_LAYOUT, 8)) != (18, 14)
                    or hashlib.sha256(self.rom.read(ORIGINAL, END - START)).hexdigest() != BLOCK_SHA):
                raise RomError('Duplicate map pointer or canonical map differs')
            self._reference_check(True)
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
