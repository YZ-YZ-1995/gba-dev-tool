"""Recover the tail of one losslessly recompressed original front sprite."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x15092FC, 0x15096A4, 0x150970E, 974
PACKED_SHA = '0d5c927e5e98424c501cae29d1c1af355354e1fa69170534dcd4764016a55e17'
SOURCE_SHA = '35f2054ec411be2b4b9856ed9d5398d2f03a2a080edaed393e915fc8205ffb63'
DECODED_SHA = 'e6a902c69dcd08f9f04d98fa3394d2be7507b7a59b6e115e0c3b975f92f15d94'

STREAMS = (
    (0xD13D2C, 0xD16021, 16128,
     'b42c9e0b3b730106225da3dbbe54cd403277da31f43708af720ab3c88716258f',
     'bc001d41c6d4d94124b645c7d193ef4522e604bf0509945f0ab2f502d3159738'),
    (0x161DE58, 0x161E07D, 2048,
     'b028f94f4235dc8da38671c4c35c10dcfe00b3d016837a7faeddddcea7e59d80',
     'cc95121ae60758244a6cd1570d3af4036cbdef4739bff67de3fdd7a50ec975db'),
)
COINCIDENCES = {0xD15521: 0x0B509352, 0x161DFC4: 0x09509703}



def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species974_front.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedFront974Recovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Sprite recompression requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        source = self.rom.source
        original = self.resources._asset(SPECIES, 'front_sprite', source=True)
        packed = _packed()
        decoded, consumed = _decode_lz77(packed, 0x10000)
        spans = self.resources._source_intervals()
        if (original['offset'] != START or original['size'] != END - START
                or _sha(original['data']) != SOURCE_SHA or _sha(original['decoded']) != DECODED_SHA
                or len(packed) + 1 != TAIL - START or _sha(packed) != PACKED_SHA
                or consumed != len(packed) or decoded != original['decoded']
                or (START, END) not in spans or any(a < END and START < b and (a, b) != (START, END)
                                                     for a, b in spans)):
            raise RomError('Recompressed sprite ownership or decoded pixels differ')
        for start, end, size, packed_sha, decoded_sha in STREAMS:
            stream = source[start:end]
            pixels, used = _decode_lz77(stream, 0x10000, allow_overrun=True)
            if (_sha(stream) != packed_sha or _sha(pixels) != decoded_sha
                    or len(pixels) != size or used != len(stream)):
                raise RomError('Sprite mirror coincidence stream differs')
        other = self.resources._asset(980, 'back_sprite', source=True)
        if (other['offset'] != STREAMS[1][0] or other['size'] != STREAMS[1][1] - STREAMS[1][0]
                or struct.unpack_from('<I', source, 0x3DF768)[0] != GBA_BASE + STREAMS[0][0]):
            raise RomError('Sprite mirror coincidence ownership differs')
        refs = {original['pointer_offset']: GBA_BASE + START, **COINCIDENCES}
        if dict(_refs(source)) != refs:
            raise RomError('Sprite has unreviewed source mirror references')
        return {'owners': [(START, END)], 'bytes': END - TAIL}

    @property
    def active(self):
        return any(a <= TAIL and END <= b for a, b in self.rom.recycled_ranges)

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            if self.validate():
                raise RomError('Sprite recompression is already invalid')
            return plan
        cell = self.resources._pointer_at(SPECIES, 'front_sprite')
        if rom.pointer(cell) != START or rom.read(START, END - START) != rom.source[START:END]:
            raise RomError('Sprite or its live pointer was edited')
        if (any(rom.read(start, end - start) != rom.source[start:end]
                for start, end, _, _, _ in STREAMS)
                or rom.read(0x3DF768, 4) != rom.source[0x3DF768:0x3DF76C]):
            raise RomError('Sprite mirror coincidence stream was edited')
        refs = {cell: GBA_BASE + START, **COINCIDENCES}
        for site, value in _refs(rom.data):
            if refs.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Sprite has an unreviewed live mirror reference at {site:X}')
        if any(a < END and START < b for a, b in rom.allocations):
            raise RomError('Sprite overlaps an existing allocation')
        with rom.transaction('Recover losslessly recompressed front sprite tail'):
            self._authorize(START, END)
            rom.write(START, _packed() + b'\0')
            rom.recycle(TAIL, END)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            if (self.rom.pointer(self.resources._pointer_at(SPECIES, 'front_sprite')) != START
                    or self.rom.read(START, TAIL - START) != _packed() + b'\0'
                    or any(self.rom.read(start, end - start) != self.rom.source[start:end]
                           for start, end, _, _, _ in STREAMS)
                    or self.rom.read(0x3DF768, 4) != self.rom.source[0x3DF768:0x3DF76C]
                    or self.resources._asset(SPECIES, 'front_sprite')['decoded']
                    != self.resources._asset(SPECIES, 'front_sprite', source=True)['decoded']):
                raise RomError('Recompressed sprite differs from the original')
            for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
                for species in range(self.adapter.species_count):
                    cell = self.resources._pointer_at(species, kind)
                    pointer = struct.unpack('<I', self.rom.read(cell, 4))[0]
                    if kind == 'icon' and species >= SOURCE_COUNT and MIRROR_BASE <= pointer < MIRROR_BASE + 0x2000000:
                        target = icon_offset(self.rom, species, pointer)
                    else:
                        target = self.rom.pointer(cell)
                    if TAIL <= target < END:
                        asset = self.resources._asset(species, kind)
                        if not any(TAIL <= a == target and target + asset['size'] <= b <= END
                                   for a, b in self.rom.allocations):
                            raise RomError('Unallocated resource references the recycled sprite tail')
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
