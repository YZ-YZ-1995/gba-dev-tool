"""Recover the tail of one losslessly recompressed original back sprite."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x1507ABC, 0x1507D78, 0x1507DD6, 1112
PACKED_SHA = '51d831a1bed3a2f0a5b4d2ccafab011be6fe37ffcd5e289bee06858b0e03c969'
SOURCE_SHA = '8bb143ade542e75e7c59ff347d6b26c1d0a7e7a9a1a74af049252d76d44d91a1'
DECODED_SHA = 'ad6a12131176dfab0c72046f004f95995eef5f76cfea73652162412f5e53eca3'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species1112_back.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedBack1112Recovery:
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
        other = self.resources._asset(118, 'front_sprite', source=True)
        if (other['offset'] != 0x11E8C44 or other['size'] != 0x55C
                or _sha(other['data']) != '02d1f6b84de351fa1f11503627f2d397c3c64e58f429b576d79c849637c5b924'
                or _sha(other['decoded']) != 'bbc3d8ae4b3d01fc35a4f9ccccf4fa532eb34a6b98da7a887874f1feee8ad469'
                or struct.unpack_from('<I', source, 0x11E8F0D)[0] != 0x0B507C30):
            raise RomError('Sprite mirror coincidence is not the reviewed image stream')
        if source[0xF1D2E4:0xF1D2EC] != bytes.fromhex('4f73466f7d500d02'):
            raise RomError('Sprite base-stat coincidence differs')
        if dict(_refs(source)) != {original['pointer_offset']: GBA_BASE + START,
                                   0x11E8F0D: 0x0B507C30, 0xF1D2E7: 0x0D507D6F}:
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
        if rom.read(0x11E8C44, 0x55C) != rom.source[0x11E8C44:0x11E91A0]:
            raise RomError('Sprite mirror coincidence image was edited')
        stat_site = self.adapter.species_offset('species') + 695 * 28 + 3
        if rom.read(stat_site, 4) != bytes.fromhex('6f7d500d'):
            raise RomError('Sprite base-stat coincidence was edited')
        refs = {cell: GBA_BASE + START, 0x11E8F0D: 0x0B507C30, stat_site: 0x0D507D6F}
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
                    or self.rom.read(0x11E8C44, 0x55C) != self.rom.source[0x11E8C44:0x11E91A0]
                    or self.rom.read(self.adapter.species_offset('species') + 695 * 28 + 3, 4)
                       != bytes.fromhex('6f7d500d')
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
