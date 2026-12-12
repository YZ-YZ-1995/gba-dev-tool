"""Recover a front-sprite tail while preserving its complete native LZ output."""
import hashlib
from pathlib import Path

from .repacked_sprites15e78_recovery import _full
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x15E953C, 0x15E9C40, 0x15E9E00, 267
SOURCE_SHA = '9c26776c0c96c53157e77fdc42c0266c351fe967d9d41c2c56d5267279abedca'
PACKED_SHA = '6149b4f7d2a5afba8e5618254aa3519833ca2c98c61483495ddbef3d9f53d2d8'
OUTPUT_SHA = '5165b0884f54ef851bfafc5c154a72c3161f5bb4995928a549884426d5503304'
FALSE_SITES = (0x6A87, 0x6ADD, 0x7755D0, 0x13401ED, 0x14991D)
ORIGINS = (
    (0x7739B0, 0x775816, '4f64d7234c0c19b8e3767f68608110b30f82fac2ab35227160dda30518ef8732'),
    (0x133FF40, 0x1340292, '24a0b7523c93d3befc705a4eb6f77d94ed7059dc0b021c5785eca0dde5305e42'),
)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species267_front_full.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedFront267Recovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Sprite recompression requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        source = self.rom.source
        asset = self.resources._asset(SPECIES, 'front_sprite', source=True)
        packed = _packed()
        declared, original, consumed = _full(source[START:END])
        new_declared, decoded, new_consumed = _full(packed)
        spans = self.resources._source_intervals()
        if (asset['offset'] != START or asset['size'] != END - START
                or _sha(asset['data']) != SOURCE_SHA or _sha(packed) != PACKED_SHA
                or declared != 4096 or len(original) != 4098 or _sha(original) != OUTPUT_SHA
                or (new_declared, decoded) != (declared, original)
                or consumed != END - START or new_consumed != len(packed)
                or len(packed) + 2 != TAIL - START
                or (START, END) not in spans
                or any(a < END and START < b and (a, b) != (START, END) for a, b in spans)):
            raise RomError('Sprite ownership or complete native LZ output differs')
        for index in range(SOURCE_COUNT):
            pointer = int.from_bytes(source[0xF47220 + index * 4:0xF47224 + index * 4], 'little')
            offset = (pointer - GBA_BASE) & 0x1ffffff
            if offset < END and START < offset + 32:
                raise RomError('Sprite overlaps a native footprint bitmap')
        for a, b, digest in ORIGINS:
            if _sha(source[a:b]) != digest:
                raise RomError('Sprite mirror reference origin differs')
        refs = {asset['pointer_offset']: GBA_BASE + START}
        refs.update({site: int.from_bytes(source[site:site + 4], 'little') for site in FALSE_SITES})
        if dict(_refs(source)) != refs:
            raise RomError('Sprite has unreviewed source mirror references')
        return {'owners': [(START, END)], 'bytes': END - TAIL,
                'declared_output_bytes': declared, 'complete_final_token_bytes': len(original)}

    @property
    def active(self):
        return any(a <= TAIL and END <= b for a, b in self.rom.recycled_ranges)

    def _origins_unchanged(self):
        rom = self.rom
        return (all(rom.read(a, b - a) == rom.source[a:b] for a, b, _ in ORIGINS)
                and all(rom.read(site - 5, 14) == rom.source[site - 5:site + 9]
                        for site in FALSE_SITES))

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            if self.validate():
                raise RomError('Sprite recompression is already invalid')
            return plan
        cell = self.resources._pointer_at(SPECIES, 'front_sprite')
        if (rom.pointer(cell) != START or rom.read(START, END - START) != rom.source[START:END]
                or not self._origins_unchanged()):
            raise RomError('Sprite, pointer or reference origin was edited')
        refs = {cell: GBA_BASE + START}
        refs.update({site: int.from_bytes(rom.source[site:site + 4], 'little') for site in FALSE_SITES})
        for site, value in _refs(rom.data):
            if refs.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Sprite has an unreviewed live mirror reference at {site:X}')
        if any(a < END and START < b for a, b in rom.allocations):
            raise RomError('Sprite overlaps an existing allocation')
        with rom.transaction('Recover a losslessly recompressed front sprite tail'):
            self._authorize(START, END)
            rom.write(START, _packed() + b'\0\0')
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
                    or self.rom.read(START, TAIL - START) != _packed() + b'\0\0'
                    or not self._origins_unchanged()):
                raise RomError('Recompressed sprite or reference origin differs')
            for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
                for species in range(self.adapter.species_count):
                    cell = self.resources._pointer_at(species, kind)
                    pointer = int.from_bytes(self.rom.read(cell, 4), 'little')
                    target = (icon_offset(self.rom, species, pointer)
                              if kind == 'icon' and species >= SOURCE_COUNT
                              and MIRROR_BASE <= pointer < MIRROR_BASE + 0x2000000
                              else self.rom.pointer(cell))
                    if TAIL <= target < END:
                        asset = self.resources._asset(species, kind)
                        if not any(TAIL <= a == target and target + asset['size'] <= b <= END
                                   for a, b in self.rom.allocations):
                            raise RomError('Unallocated resource references recycled sprite tail')
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
