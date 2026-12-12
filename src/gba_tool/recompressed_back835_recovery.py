"""Recover the tail of one losslessly recompressed original back sprite."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x139F708, 0x139F9A0, 0x139F9E9, 835
PACKED_SHA = '66c161f9375ae18690d88655234620d5de17474961b8c4a505f42e959d6159f9'
SOURCE_SHA = '436c9f68fd2370f74e4bb8838399b2830abdd405fc9fc0b0d0101e03ce9955b4'
DECODED_SHA = 'dceb5d6d6897a927dd5f2658e8179e6b5861a84b2c38c6256f0f7e41c4fc18f2'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species835_back.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedBack835Recovery:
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
                or len(packed) + 3 != TAIL - START or _sha(packed) != PACKED_SHA
                or consumed != len(packed) or decoded != original['decoded']
                or (START, END) not in spans or any(a < END and START < b and (a, b) != (START, END)
                                                     for a, b in spans)):
            raise RomError('Recompressed sprite ownership or decoded pixels differ')
        other = self.resources._asset(103, 'front_sprite', source=True)
        if (other['offset'] != 0x11DED5C or other['size'] != 0x88C
                or _sha(other['data']) != '139e886964fd2a5e868e5d9274f62eaa1ba764e0d2d7c6de503ae427b7fb7fb6'
                or _sha(other['decoded']) != '66ed156d6098dee6ca4f732b2c9aa48088420980dcca3047b75d5e3f1a176016'
                or struct.unpack_from('<I', source, 0x11DF573)[0] != 0x0B39F860):
            raise RomError('Sprite mirror coincidence is not the reviewed image stream')
        if dict(_refs(source)) != {original['pointer_offset']: GBA_BASE + START, 0x11DF573: 0x0B39F860}:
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
        if rom.read(0x11DED5C, 0x88C) != rom.source[0x11DED5C:0x11DF5E8]:
            raise RomError('Sprite mirror coincidence image was edited')
        refs = {cell: GBA_BASE + START, 0x11DF573: 0x0B39F860}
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
            rom.write(START, _packed() + bytes(3))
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
                    or self.rom.read(START, TAIL - START) != _packed() + bytes(3)
                    or self.rom.read(0x11DED5C, 0x88C) != self.rom.source[0x11DED5C:0x11DF5E8]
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
