"""Move three identical back-image references to an untouched source copy."""

import hashlib
import struct

from .learnset_recovery import _words_into
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset

VICTIM, DONOR, SIZE = 0xBFC570, 0xD3F7D4, 963
DIGEST = '272bce9379726b76421cd0b0f86121fdd182dde8d8ddc2e6fb0ea6779d6f3902'
SPECIES = (875, 879, 880, 881, 883)
_SOURCE_PLAN = None


class SharedBackRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Shared back recovery requires the exact verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source = self.rom.source
        victim = self.resources._asset(875, 'back_sprite', source=True)
        donor = self.resources._asset(886, 'back_sprite', source=True)
        if (victim['offset'] != VICTIM or donor['offset'] != DONOR
                or victim['size'] != SIZE or donor['size'] != SIZE
                or victim['data'] != donor['data'] or victim['decoded'] != donor['decoded']
                or hashlib.sha256(victim['data']).hexdigest() != DIGEST):
            raise RomError('Reviewed shared back images differ')
        spans = self.resources._source_intervals()
        if ((VICTIM, VICTIM + SIZE) not in spans or any(
                a < VICTIM + SIZE and VICTIM < b and (a, b) != (VICTIM, VICTIM + SIZE)
                for a, b in spans)):
            raise RomError('Shared back image overlaps a source resource')
        if dict(_words_into(source, [(VICTIM, VICTIM + SIZE)])) != {victim['pointer_offset']: VICTIM}:
            raise RomError('Shared back image has unreviewed source references')
        _SOURCE_PLAN = {'owners': [(VICTIM, VICTIM + SIZE)]}
        return _SOURCE_PLAN

    @property
    def active(self):
        return any(a <= VICTIM and VICTIM + SIZE <= b for a, b in self.rom.recycled_ranges)

    def apply(self):
        if self.active:
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
            return self.prepare()
        plan, rom = self.prepare(), self.rom
        cells = [self.resources._pointer_at(s, 'back_sprite') for s in SPECIES]
        if (any(rom.pointer(cell) != VICTIM for cell in cells)
                or rom.pointer(self.resources._pointer_at(886, 'back_sprite')) != DONOR
                or rom.read(VICTIM, SIZE) != rom.source[VICTIM:VICTIM + SIZE]
                or rom.read(DONOR, SIZE) != rom.source[DONOR:DONOR + SIZE]):
            raise RomError('Shared back images or their references were edited')
        for site, target in _words_into(rom.data, plan['owners']):
            if site in cells and target == VICTIM:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Shared back image has an unreviewed live reference at {site:X}')
        with rom.transaction('Recover shared duplicate back image'):
            self._authorize(VICTIM, VICTIM + SIZE)
            for cell in cells:
                rom.write_pointer(cell, DONOR)
            rom.recycle(VICTIM, VICTIM + SIZE)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        if (self.rom.read(DONOR, SIZE) != self.rom.source[DONOR:DONOR + SIZE]
                or any(self.rom.pointer(self.resources._pointer_at(s, 'back_sprite')) != DONOR
                       for s in SPECIES)):
            return [{'severity': 'error', 'message': 'Shared back pointers or donor differ'}]
        for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
            for species in range(self.adapter.species_count):
                if species in (0, 1199):
                    continue
                cell = self.resources._pointer_at(species, kind)
                pointer = struct.unpack('<I', self.rom.read(cell, 4))[0]
                if kind == 'icon' and species >= SOURCE_COUNT and MIRROR_BASE <= pointer < MIRROR_BASE + 0x02000000:
                    start = icon_offset(self.rom, species, pointer)
                    size = 512
                else:
                    start = self.rom.pointer(cell)
                    size = 1024 if kind == 'icon' else 0
                if not VICTIM - 0x10000 <= start < VICTIM + SIZE:
                    continue
                if kind != 'icon':
                    size = self.resources._asset(species, kind)['size']
                end = start + size
                if start < VICTIM + SIZE and VICTIM < end:
                    if not any(a <= start and end <= b for a, b in self.rom.allocations):
                        return [{'severity': 'error', 'message': 'Unowned image overlaps shared back'}]
        return []
