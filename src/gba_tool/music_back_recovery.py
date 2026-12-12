"""Recover duplicate back sprites whose apparent extra pointers are music commands."""
import hashlib
import struct

from .learnset_recovery import _words_into
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset

DONOR, SIZE = 0xBE10BC, 811
DIGEST = 'c398850722c3885c3a49098a948a81aa9a8ac51c535ad49020c3e066857664e1'
VICTIMS = ((1047, 0xBE9744), (1051, 0xBE2BA4))
# The four-byte matches straddle independently addressed M4A track events.
TRACKS = (
    (0x968D5D, 0x968F86, 0x969EE8, 0x968EA2, 0xBE9878,
     'd4be43d2c652188cbb5af884eed0ee1c313803d5d81ee449950e02e87831e849'),
    (0x938795, 0x938A23, 0x9397F4, 0x93879F, 0xBE2CC2,
     'fe277ea96576ce16c34a4969a1e283466ece36237e198db52b330590fabbac95'),
)
_SOURCE_PLAN = None


class MusicBackRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Music back recovery requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source, resources = self.rom.source, self.resources
        donor = resources._asset(1045, 'back_sprite', source=True)
        if donor['offset'] != DONOR or donor['size'] != SIZE or hashlib.sha256(donor['data']).hexdigest() != DIGEST:
            raise RomError('Reviewed music back donor differs')
        spans, refs, owners = resources._source_intervals(), {}, []
        for species, start in VICTIMS:
            asset = resources._asset(species, 'back_sprite', source=True)
            end = start + SIZE
            if (asset['offset'] != start or asset['size'] != SIZE or asset['data'] != donor['data']
                    or asset['decoded'] != donor['decoded']):
                raise RomError('Reviewed music back duplicate differs')
            if ((start, end) not in spans or any(a < end and start < b and (a, b) != (start, end)
                                                 for a, b in spans)):
                raise RomError('Music back duplicate overlaps another resource')
            owners.append((start, end))
            refs[asset['pointer_offset']] = start
        for start, end, cell, site, target, digest in TRACKS:
            if (not start <= site < site + 4 <= end
                    or hashlib.sha256(source[start:end]).hexdigest() != digest
                    or struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start
                    or struct.unpack_from('<I', source, site)[0] != GBA_BASE + target):
                raise RomError('Reviewed music track coincidence differs')
            refs[site] = target
        if dict(_words_into(source, owners)) != refs:
            raise RomError('Music back duplicate has an unreviewed reference')
        _SOURCE_PLAN = {'owners': owners, 'refs': refs, 'bytes': 2 * SIZE}
        return _SOURCE_PLAN

    @property
    def active(self):
        return all(any(a <= start and start + SIZE <= b for a, b in self.rom.recycled_ranges)
                   for _, start in VICTIMS)

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        if any(any(a < start + SIZE and start < b for a, b in rom.recycled_ranges) for _, start in VICTIMS):
            raise RomError('Music back recovery has a partially retired state')
        refs = {site: target for _, _, _, site, target, _ in TRACKS}
        for species, start in VICTIMS:
            cell = self.resources._pointer_at(species, 'back_sprite')
            if (rom.pointer(cell) != start or rom.read(start, SIZE) != rom.source[start:start + SIZE]
                    or rom.read(DONOR, SIZE) != rom.source[DONOR:DONOR + SIZE]):
                raise RomError('Music back duplicate or its references differ')
            refs[cell] = start
        for start, end, cell, _, _, _ in TRACKS:
            if (rom.read(start, end - start) != rom.source[start:end]
                    or rom.read(cell, 4) != rom.source[cell:cell + 4]):
                raise RomError('Reviewed music track was edited')
        for site, target in _words_into(rom.data, plan['owners']):
            if refs.get(site) == target:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Music back duplicate has an unreviewed live reference at {site:X}')
        with rom.transaction('Recover duplicate back sprites with music-byte coincidences'):
            for species, start in VICTIMS:
                self._authorize(start, start + SIZE)
                rom.write_pointer(self.resources._pointer_at(species, 'back_sprite'), DONOR)
                rom.recycle(start, start + SIZE)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        retired = [any(a <= start and start + SIZE <= b for a, b in self.rom.recycled_ranges)
                   for _, start in VICTIMS]
        if not any(retired):
            return []
        if not all(retired):
            return [{'severity': 'error', 'message': 'Only part of music back recovery is active'}]
        if (self.rom.read(DONOR, SIZE) != self.rom.source[DONOR:DONOR + SIZE]
                or any(self.rom.pointer(self.resources._pointer_at(species, 'back_sprite')) != DONOR
                       for species, _ in VICTIMS)):
            return [{'severity': 'error', 'message': 'Music back donor or pointers differ'}]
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
                for _, victim in VICTIMS:
                    if not victim - 0x10000 <= start < victim + SIZE:
                        continue
                    if kind != 'icon':
                        size = self.resources._asset(species, kind)['size']
                    end = start + size
                    if start < victim + SIZE and victim < end:
                        if species >= SOURCE_COUNT and any(a <= start and end <= b for a, b in self.rom.allocations):
                            continue
                        return [{'severity': 'error', 'message': 'Unowned image overlaps recovered music back'}]
        return []
