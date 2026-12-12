"""Recover the tail of one losslessly recompressed, verified front sprite."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x15855A4, 0x1585F90, 0x1586074, 536
PACKED_SHA = '619ac75dd87b8617f9fdb3f19c0ca1a8b8253faa4c6fd104c1ff9a395af32aba'
SOURCE_SHA = 'dbdf9258a9fc48122818b64ed9ade5358ffde772c56be1bb211c36470df6f5c0'
DECODED_SHA = 'ae937098a03070216d0988594bb385a1e92e09300865a6f1bc4daf7e904f43da'
IMAGES = ((465, 0x161C50C, 0x161CA03, 0x161C9E9,
           '1ef5c32270eabedceb7d2d0fc4fc38a97eac5a8a0f23baf94978e07e4ec2a0f1'),
          (70, 0x11CA730, 0x11CAC74, 0x11CAB3B,
           '8fb3d3048e3acd55448e1b70f3b23517dac9a204cd3f2888d5b8d951d3fb7b0b'))
PCM = (0x8DA388, 0x8DBBC0, 0x6981CC, 0x8DB213)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species536_front.lz').read_bytes()


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedFront536Recovery:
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
                or len(packed) != 2538 or _sha(packed) != PACKED_SHA
                or consumed != len(packed) or decoded != original['decoded']
                or (START, END) not in spans or any(a < END and START < b and (a, b) != (START, END)
                                                     for a, b in spans)):
            raise RomError('Recompressed sprite ownership or decoded pixels differ')
        refs = {original['pointer_offset']: GBA_BASE + START}
        for species, start, end, site, digest in IMAGES:
            image = self.resources._asset(species, 'front_sprite', source=True)
            if (image['offset'] != start or image['size'] != end - start or _sha(image['data']) != digest
                    or not start <= site < site + 4 <= end):
                raise RomError('Sprite compressed-data reference evidence differs')
            refs[site] = struct.unpack_from('<I', source, site)[0]
        start, end, cell, site = PCM
        if (struct.unpack_from('<HHIII', source, start) != (0, 0x4000, 13700096, 5288, 6183)
                or end != start + 16 + 6184 or struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start
                or not start + 16 <= site < site + 4 <= end
                or _sha(source[start:end]) != '3443f87f298533a955173fa9b1c58102505f29cf48dc3266c55c704317ddaff4'):
            raise RomError('Sprite PCM reference evidence differs')
        refs[site] = struct.unpack_from('<I', source, site)[0]
        if dict(_refs(source)) != refs:
            raise RomError('Sprite has unreviewed source mirror references')
        return {'owners': [(START, END)], 'bytes': END - TAIL, 'refs': refs}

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
        refs = {cell: GBA_BASE + START}
        for _, start, end, site, _ in IMAGES:
            if rom.read(start, end - start) != rom.source[start:end]:
                raise RomError('Sprite compressed-data evidence was edited')
            refs[site] = plan['refs'][site]
        start, end, cell, site = PCM
        if rom.read(start, end - start) != rom.source[start:end] or rom.read(cell, 4) != rom.source[cell:cell + 4]:
            raise RomError('Sprite PCM evidence was edited')
        refs[site] = plan['refs'][site]
        for site, value in _refs(rom.data):
            if refs.get(site) == value:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Sprite has an unreviewed live mirror reference at {site:X}')
        with rom.transaction('Recover losslessly recompressed front sprite tail'):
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
