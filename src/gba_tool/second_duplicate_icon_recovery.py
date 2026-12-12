"""Recover a byte-identical, independently owned original icon."""

import hashlib
import struct

from .learnset_recovery import _words_into
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset

VICTIM, DONOR, SIZE = 0xBF6D68, 0x1160800, 1024
SHA = 'cb0d1d794a123a85619ccce45c4e644a68bc6e20294b33dc96d65d83819f5597'
MATCHES = (
    (0x129FEC1, 0xBF6F28, 441, 0x129F9B0, 0x12A0113,
     'e9abaf3804fc459ff69aa6196be3d1cef1d6cb7a4b9985baf1ddfa1669a2f47a'),
)
_SOURCE_PLAN = None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class SecondDuplicateIconRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Duplicate icon recovery requires the exact verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source, resources = self.rom.source, self.resources
        old = resources._asset(1044, 'icon', source=True)
        donor = resources._asset(826, 'icon', source=True)
        if (old['offset'] != VICTIM or donor['offset'] != DONOR or old['size'] != SIZE
                or donor['size'] != SIZE or _sha(old['data']) != SHA or old['data'] != donor['data']):
            raise RomError('Reviewed duplicate icon differs')
        spans = resources._source_intervals()
        if ((VICTIM, VICTIM + SIZE) not in spans or any(
                a < VICTIM + SIZE and VICTIM < b and (a, b) != (VICTIM, VICTIM + SIZE)
                for a, b in spans)):
            raise RomError('Duplicate icon overlaps another source resource')
        references = {old['pointer_offset']: VICTIM}
        for site, target, species, start, end, digest in MATCHES:
            asset = resources._asset(species, 'front_sprite', source=True)
            if (asset['offset'] != start or asset['size'] != end-start
                    or _sha(asset['data']) != digest or not start <= site < site+4 <= end
                    or struct.unpack_from('<I', source, site)[0] != GBA_BASE+target):
                raise RomError('Duplicate icon compressed-byte evidence differs')
            references[site] = target
        if dict(_words_into(source, [(VICTIM, VICTIM+SIZE)])) != references:
            raise RomError('Duplicate icon source has unreviewed references')
        _SOURCE_PLAN = {'owners': [(VICTIM, VICTIM+SIZE)], 'bytes': SIZE}
        return _SOURCE_PLAN

    @property
    def active(self):
        return any(a <= VICTIM and VICTIM+SIZE <= b for a, b in self.rom.recycled_ranges)

    def apply(self):
        if self.active:
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
            return self.prepare()
        plan, rom = self.prepare(), self.rom
        cells = [self.resources._pointer_at(species, 'icon') for species in (1044, 1045, 1046)]
        if (any(rom.pointer(cell) != VICTIM for cell in cells) or rom.read(VICTIM, SIZE) != rom.source[VICTIM:VICTIM+SIZE]
                or rom.read(DONOR, SIZE) != rom.source[DONOR:DONOR+SIZE]):
            raise RomError('Duplicate icon or donor was edited')
        references = {cell: VICTIM for cell in cells}
        for site, target, _, start, end, _ in MATCHES:
            if rom.read(start, end-start) != rom.source[start:end]:
                raise RomError('Duplicate icon byte-origin image was edited')
            references[site] = target
        for site, target in _words_into(rom.data, plan['owners']):
            if references.get(site) == target:
                continue
            dead = any(a <= site and site+4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site+4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Duplicate icon has an unreviewed live reference at {site:X}')
        with rom.transaction('Recover reviewed duplicate icon'):
            self._authorize(VICTIM, VICTIM+SIZE)
            for cell in cells:
                rom.write_pointer(cell, DONOR)
            rom.recycle(VICTIM, VICTIM+SIZE)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        if any(self.rom.pointer(self.resources._pointer_at(species, 'icon')) != DONOR
               for species in (1044, 1045, 1046)):
            return [{'severity': 'error', 'message': 'Recovered icon pointer differs from donor'}]
        for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
            for species in range(self.adapter.species_count):
                cell = self.resources._pointer_at(species, kind)
                pointer = struct.unpack('<I', self.rom.read(cell, 4))[0]
                if kind == 'icon' and species >= SOURCE_COUNT and MIRROR_BASE <= pointer < MIRROR_BASE+0x02000000:
                    target = icon_offset(self.rom, species, pointer)
                    if VICTIM <= target and target+512 <= VICTIM+SIZE:
                        continue
                else:
                    target = self.rom.pointer(cell)
                if kind == 'icon':
                    overlaps = target < VICTIM+SIZE and VICTIM < target+SIZE
                elif VICTIM-0x10000 <= target < VICTIM+SIZE and species not in (0, 1199):
                    asset = self.resources._asset(species, kind)
                    overlaps = target < VICTIM+SIZE and VICTIM < target+asset['size']
                else:
                    overlaps = VICTIM <= target < VICTIM+SIZE
                if overlaps:
                    if species >= SOURCE_COUNT:
                        asset = self.resources._asset(species, kind)
                        if any(a <= target and target + asset['size'] <= b for a, b in self.rom.allocations):
                            continue
                    return [{'severity': 'error', 'message': 'Live image references retired duplicate icon'}]
        return []
