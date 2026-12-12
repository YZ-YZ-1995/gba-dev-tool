"""Recover duplicate back sprites with reviewed data-byte coincidences."""

import hashlib
import struct

from .learnset_recovery import _words_into
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset


VICTIMS = (
    (882, 878, 0xD3D3B4, 0xBFE020, 963,
     'e6b188886af17d015b0ad11c8dff85bece6b3834d31128b825c5084311c0a963'),
    (1049, 1045, 0xBEA03C, 0xBE10BC, 811,
     'c398850722c3885c3a49098a948a81aa9a8ac51c535ad49020c3e066857664e1'),
)
# Full original PCM payloads and a complete LZ tilemap contain these byte coincidences.
PCM = ((0x70AE74, 0x70DE64, 0x6965DC, 0x70BA03, 0xD3D3CA,
        '7bf6957fd712e14be701140b00978f8413e4e26a576fd08be1e0300bacc69960'),
       (0x6BEF94, 0x6C258D, 0x676170, 0x6BF034, 0xD3D6FF,
        'da6bcbec089ba0934ed738b58a6575747d4a6dcc43369b26a6283d8b5ac4925d'))
TILE = (0xD78F68, 0xD7950A, 0xD79475, 0xBEA313)
_SOURCE_PLAN = None


def sha(data):
    return hashlib.sha256(data).hexdigest()


class TypedBackRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Typed duplicate recovery requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source = self.rom.source
        spans = self.resources._source_intervals()
        owners, refs = [], {}
        for species, donor_species, start, donor, size, digest in VICTIMS:
            asset = self.resources._asset(species, 'back_sprite', source=True)
            copy = self.resources._asset(donor_species, 'back_sprite', source=True)
            if (asset['offset'] != start or copy['offset'] != donor or asset['size'] != size
                    or asset['data'] != copy['data'] or asset['decoded'] != copy['decoded']
                    or sha(asset['data']) != digest):
                raise RomError('Reviewed duplicate back sprites differ')
            end = start + size
            if ((start, end) not in spans or any(a < end and start < b and (a, b) != (start, end)
                                                 for a, b in spans)):
                raise RomError('Duplicate back sprite overlaps a source asset')
            owners.append((start, end))
            refs[asset['pointer_offset']] = start
        for start, end, cell, site, target, digest in PCM:
            kind, status, freq, loop, last = struct.unpack_from('<HHIII', source, start)
            if (kind != 0 or status != 0x4000 or freq != 13700096 or loop > last
                    or start + 16 + last + 1 != end or not start + 16 <= site < site + 4 <= end
                    or sha(source[start:end]) != digest
                    or struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start
                    or struct.unpack_from('<I', source, site)[0] != GBA_BASE + target):
                raise RomError('Reviewed PCM coincidence differs')
            refs[site] = target
        start, end, site, target = TILE
        data = source[start:end]
        decoded, consumed = _decode_lz77(data, 0x10000, allow_overrun=True)
        if (len(decoded) != 4096 or consumed != len(data)
                or sha(data) != '14ed1856c1331d36544326130262d5f7bbae7e05c129f8c7dd13b11f308697fc'
                or sha(decoded) != 'f24f995d228446c623b2c404d7b6ec28b3bd21fe638d777ecd054f4d0b785771'
                or any(struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start
                       for cell in (0x1D79900, 0x1D7998C))
                or struct.unpack_from('<I', source, site)[0] != GBA_BASE + target):
            raise RomError('Reviewed compressed tilemap coincidence differs')
        refs[site] = target
        if dict(_words_into(source, owners)) != refs:
            raise RomError('Duplicate images have unreviewed source references')
        _SOURCE_PLAN = {'owners': owners, 'refs': refs, 'bytes': sum(b - a for a, b in owners)}
        return _SOURCE_PLAN

    @property
    def active(self):
        return all(any(a <= start and start + size <= b for a, b in self.rom.recycled_ranges)
                   for _, _, start, _, size, _ in VICTIMS)

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        refs = {site: target for site, target in plan['refs'].items()
                if site in (PCM[0][3], PCM[1][3], TILE[2])}
        for species, _, start, donor, size, _ in VICTIMS:
            cell = self.resources._pointer_at(species, 'back_sprite')
            if (rom.pointer(cell) != start or rom.read(start, size) != rom.source[start:start + size]
                    or rom.read(donor, size) != rom.source[donor:donor + size]):
                raise RomError('Duplicate images or their live references differ')
            refs[cell] = start
        for start, end, *_ in PCM:
            if rom.read(start, end - start) != rom.source[start:end]:
                raise RomError('Reviewed PCM data was edited')
        if rom.read(TILE[0], TILE[1] - TILE[0]) != rom.source[TILE[0]:TILE[1]]:
            raise RomError('Reviewed tilemap was edited')
        for site, target in _words_into(rom.data, plan['owners']):
            if refs.get(site) == target:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Duplicate image has unreviewed live reference at {site:X}')
        with rom.transaction('Recover duplicate back sprites with typed data coincidences'):
            for species, _, start, donor, size, _ in VICTIMS:
                self._authorize(start, start + size)
                rom.write_pointer(self.resources._pointer_at(species, 'back_sprite'), donor)
                rom.recycle(start, start + size)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        for species, _, _, donor, size, _ in VICTIMS:
            if (self.rom.pointer(self.resources._pointer_at(species, 'back_sprite')) != donor
                    or self.rom.read(donor, size) != self.rom.source[donor:donor + size]):
                return [{'severity': 'error', 'message': 'Recovered back image donor differs'}]
        for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
            for species in range(self.adapter.species_count):
                if species in (0, 1199):
                    continue
                cell = self.resources._pointer_at(species, kind)
                raw = struct.unpack('<I', self.rom.read(cell, 4))[0]
                if kind == 'icon' and species >= SOURCE_COUNT and MIRROR_BASE <= raw < MIRROR_BASE + 0x02000000:
                    start, size = icon_offset(self.rom, species, raw), 512
                else:
                    start = self.rom.pointer(cell)
                    size = 1024 if kind == 'icon' else 0
                for _, _, victim, _, length, _ in VICTIMS:
                    if not victim - 0x10000 <= start < victim + length:
                        continue
                    if kind != 'icon':
                        size = self.resources._asset(species, kind)['size']
                    end = start + size
                    if start < victim + length and victim < end and not any(
                            a <= start and end <= b for a, b in self.rom.allocations):
                        return [{'severity': 'error', 'message': 'Unowned image overlaps recovered back sprite'}]
        return []
