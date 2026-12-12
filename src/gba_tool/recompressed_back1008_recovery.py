"""Recover the tail of one losslessly recompressed original back sprite."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x1578A90, 0x1578E60, 0x1578EB4, 1008
PACKED_SHA = '11934881784fd06288db48f2f424843e2a07718f629fa8a6e48414365628db0a'
SOURCE_SHA = '48f3cc4894ee21d7d2c28fb1c31cb4ba8f2aafba654a618939ad1374e7361f78'
DECODED_SHA = '0ce5969ba2e741c942c13a986bab69599648ed74c4c3087e94777b78aa4a5cc8'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species1008_back.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedBack1008Recovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Sprite recompression requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        source = self.rom.source
        original = self.resources._asset(SPECIES, 'back_sprite', source=True)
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
        other = self.resources._asset(215, 'front_sprite', source=True)
        if (other['offset'] != 0x122FBA0 or other['size'] != 0x5E3
                or _sha(other['data']) != '096ea67659b3f1f310cb958a9e9ce4dcc23b408cd6de260e683902e5c8c02a94'
                or _sha(other['decoded']) != '687031ab84572145f2ddfc51e06e369df7c20cf64217bbb8b524c588618d4831'
                or struct.unpack_from('<I', source, 0x12300DA)[0] != 0x0B578B07):
            raise RomError('Sprite mirror coincidence is not the reviewed image stream')
        if dict(_refs(source)) != {original['pointer_offset']: GBA_BASE + START, 0x12300DA: 0x0B578B07}:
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
        cell = self.resources._pointer_at(SPECIES, 'back_sprite')
        if rom.pointer(cell) != START or rom.read(START, END - START) != rom.source[START:END]:
            raise RomError('Sprite or its live pointer was edited')
        if rom.read(0x122FBA0, 0x5E3) != rom.source[0x122FBA0:0x1230183]:
            raise RomError('Sprite mirror coincidence image was edited')
        refs = {cell: GBA_BASE + START, 0x12300DA: 0x0B578B07}
        for site, value in _refs(rom.data):
            if refs.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Sprite has an unreviewed live mirror reference at {site:X}')
        if any(a < END and START < b for a, b in rom.allocations):
            raise RomError('Sprite overlaps an existing allocation')
        with rom.transaction('Recover losslessly recompressed back sprite tail'):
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
            if (self.rom.pointer(self.resources._pointer_at(SPECIES, 'back_sprite')) != START
                    or self.rom.read(START, TAIL - START) != _packed() + b'\0'
                    or self.rom.read(0x122FBA0, 0x5E3) != self.rom.source[0x122FBA0:0x1230183]
                    or self.resources._asset(SPECIES, 'back_sprite')['decoded']
                    != self.resources._asset(SPECIES, 'back_sprite', source=True)['decoded']):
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
