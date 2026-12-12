"""Recover a reviewed original front-sprite tail without changing decoded bytes."""
import hashlib

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .resources import _decode_lz77
from .word_scan import rom_range_words

START, TAIL, END, SPECIES = 0x15DBCBC, 0x15DC2C0, 0x15DC397, 453
SOURCE_SHA = '1245b644d3e507741bf726b197cba6bd1d96978d6184c7679faaa28cf3af6b61'
PACKED_SHA = '7ea0c77a4780458d1e60a2972e1ccdf667d271bf329843d068d4c74edaf6bf02'
OUTPUT_SHA = 'cbe6293f0f34d35c53fc05f9789d37087cf8e6d2cbc8743b66419958fc0af2ef'


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _packed():
    from pathlib import Path
    return (Path(__file__).parent / 'data' / 'recompressed_species453_front_full.lz').read_bytes()


def _full_decode(data):
    if len(data) < 4 or data[0] != 0x10:
        raise RomError('Not a complete LZ10 stream')
    declared = int.from_bytes(data[1:4], 'little')
    if declared != 4096:
        raise RomError('Unexpected source sprite decoded size')
    out, at = bytearray(), 4
    try:
        while len(out) < declared:
            flags = data[at]
            at += 1
            for bit in range(7, -1, -1):
                if len(out) >= declared:
                    break
                if flags & (1 << bit):
                    first, second = data[at], data[at + 1]
                    at += 2
                    count = (first >> 4) + 3
                    distance = ((first & 15) << 8 | second) + 1
                    if distance > len(out):
                        raise RomError('LZ10 backreference precedes output')
                    for _ in range(count):
                        out.append(out[-distance])
                else:
                    out.append(data[at])
                    at += 1
    except IndexError:
        raise RomError('Truncated LZ10 stream') from None
    return bytes(out), at


def _refs(data):
    yield from rom_range_words(data, START, END)


class RecompressedFront453Recovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Sprite recompression requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        source = self.rom.source
        asset = self.resources._asset(SPECIES, 'front_sprite', source=True)
        packed = _packed()
        original_full, original_consumed = _full_decode(source[START:END])
        recompressed_full, consumed = _full_decode(packed)
        pixels, _ = _decode_lz77(packed, 0x10000, allow_overrun=True)
        spans = self.resources._source_intervals()
        if (asset['offset'] != START or asset['size'] != END - START
                or _sha(source[START:END]) != SOURCE_SHA or _sha(packed) != PACKED_SHA
                or _sha(original_full) != OUTPUT_SHA or len(original_full) != 4104
                or original_consumed != END - START or consumed != len(packed)
                or original_full != recompressed_full or pixels != asset['decoded']
                or len(packed) + 3 != TAIL - START
                or source[asset['pointer_offset'] + 4:asset['pointer_offset'] + 8] != bytes.fromhex('00080100')
                or (START, END) not in spans
                or any(a < END and START < b and (a, b) != (START, END) for a, b in spans)):
            raise RomError('Recompressed sprite owner, metadata or complete LZ output differs')
        if dict(_refs(source)) != {asset['pointer_offset']: GBA_BASE + START}:
            raise RomError('Sprite has unreviewed source mirror references')
        for index in range(1200):
            pointer = int.from_bytes(source[0xF47220 + index * 4:0xF47224 + index * 4], 'little')
            offset = (pointer - GBA_BASE) & 0x1FFFFFF
            if offset < END and START < offset + 32:
                raise RomError('Sprite overlaps a native footprint bitmap')
        return {'owners': [(START, END)], 'bytes': END - TAIL,
                'declared_output_bytes': 4096, 'complete_final_token_bytes': 4104,
                'original_sheet_size_bytes': 2048}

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
        oldcell = self.resources._pointer_at(SPECIES, 'front_sprite', source=True)
        if (rom.pointer(cell) != START or rom.read(START, END - START) != rom.source[START:END]
                or rom.read(cell + 4, 4) != rom.source[oldcell + 4:oldcell + 8]):
            raise RomError('Sprite, native sheet metadata or its pointer was edited')
        for site, value in _refs(rom.data):
            if site == cell and value == GBA_BASE + START:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Sprite has an unreviewed live mirror reference at {site:X}')
        if any(a < END and START < b for a, b in rom.allocations):
            raise RomError('Sprite overlaps an existing allocation')
        with rom.transaction('Recover a losslessly recompressed front sprite tail'):
            self._authorize(START, END)
            rom.write(START, _packed() + bytes(3))
            rom.recycle(TAIL, END)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            cell = self.resources._pointer_at(SPECIES, 'front_sprite')
            oldcell = self.resources._pointer_at(SPECIES, 'front_sprite', source=True)
            live_full, consumed = _full_decode(self.rom.read(START, TAIL - START))
            if (self.rom.pointer(cell) != START or self.rom.read(cell + 4, 4) != self.rom.source[oldcell + 4:oldcell + 8]
                    or self.rom.read(START, TAIL - START) != _packed() + bytes(3)
                    or consumed != len(_packed()) or _sha(live_full) != OUTPUT_SHA):
                raise RomError('Recompressed sprite or native sheet metadata differs')
            for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
                for species in range(self.adapter.species_count):
                    at = self.resources._pointer_at(species, kind)
                    pointer = int.from_bytes(self.rom.read(at, 4), 'little')
                    if kind == 'icon' and species >= SOURCE_COUNT and MIRROR_BASE <= pointer < MIRROR_BASE + 0x2000000:
                        target = icon_offset(self.rom, species, pointer)
                    else:
                        target = self.rom.pointer(at)
                    if TAIL <= target < END:
                        asset = self.resources._asset(species, kind)
                        if not any(TAIL <= a == target and target + asset['size'] <= b <= END
                                   for a, b in self.rom.allocations):
                            raise RomError('Unallocated resource references recycled sprite tail')
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
