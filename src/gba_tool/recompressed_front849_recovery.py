"""Recover the tail of one losslessly recompressed original front sprite."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x158DF28, 0x158E40C, 0x158E497, 849
PACKED_SHA = 'd33dbabdac2260009f3407ed6915d90c46e8df1762f2b868529348a2ce3d8c22'
SOURCE_SHA = 'd81d213e27930fd4fcb94362962770e85b8ed9c8b8bb061afa6e6f21a2f58584'
DECODED_SHA = '19cfa5b6dbef6e4de1288fee6a7d25b436189f68f8a196319d376fc4a585b414'

CODE = ((0x1F030F8, bytes.fromhex('1201b3523c19064a064ba400a958e3580b43ab50f8bdc046')),
        (0x1F0318C, bytes.fromhex('064a3c19b352074a074ba400a958e3580b43ab50f8bdc046')),
        (0x1F032A2, bytes.fromhex('1b0c054aab52064a074ba400b158e3580b43b35070bd905d')))


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species849_front.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedFront849Recovery:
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
        for start, expected in CODE:
            if source[start:start + len(expected)] != expected:
                raise RomError('Sprite mirror coincidence instructions differ')
        refs = {original['pointer_offset']: GBA_BASE + START}
        refs.update({site: 0x0B58E358 for site in (0x1F03105, 0x1F03199, 0x1F032AF)})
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
        if any(rom.read(start, len(expected)) != expected for start, expected in CODE):
            raise RomError('Sprite mirror coincidence instructions were edited')
        refs = {cell: GBA_BASE + START}
        refs.update({site: 0x0B58E358 for site in (0x1F03105, 0x1F03199, 0x1F032AF)})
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
                    or any(self.rom.read(start, len(expected)) != expected for start, expected in CODE)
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
