"""Recover the reserved icon only after relocating its three exact references."""
import struct

from .learnset_recovery import _words_into
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset

VICTIM, DONOR, SIZE = 0xC2FA20, 0xC30388, 1024
# The two reserved, invalid original assets point inside the reserved icon.
REFERENCES = (('icon', 0, 0), ('back_sprite', 1199, 0x2A8),
              ('normal_palette', 1199, 0x280))
SOURCE_CELLS = (0xF2A020, 0xF25518, 0xF27A98)
_SOURCE_PLAN = None


class ReservedIconRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Reserved icon recovery requires the exact verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source = self.rom.source
        old = self.resources._asset(0, 'icon', source=True)
        donor = self.resources._asset(1, 'icon', source=True)
        if (old['offset'] != VICTIM or donor['offset'] != DONOR or old['size'] != SIZE
                or old['data'] != donor['data'] or source[VICTIM:VICTIM + SIZE] != source[DONOR:DONOR + SIZE]):
            raise RomError('Reserved duplicate icon differs')
        spans = self.resources._source_intervals()
        if ((VICTIM, VICTIM + SIZE) not in spans or any(
                a < VICTIM + SIZE and VICTIM < b and (a, b) != (VICTIM, VICTIM + SIZE)
                for a, b in spans)):
            raise RomError('Reserved icon overlaps another valid resource')
        references = {cell: VICTIM + row[2] for cell, row in zip(SOURCE_CELLS, REFERENCES)}
        if dict(_words_into(source, [(VICTIM, VICTIM + SIZE)])) != references:
            raise RomError('Reserved icon has unreviewed source references')
        _SOURCE_PLAN = {'owners': [(VICTIM, VICTIM + SIZE)], 'bytes': SIZE}
        return _SOURCE_PLAN

    @property
    def active(self):
        return any(a <= VICTIM and VICTIM + SIZE <= b for a, b in self.rom.recycled_ranges)

    def relocated(self, kind, species):
        return self.active and any(kind == k and species == n and
            struct.unpack('<I', self.rom.read(self.resources._pointer_at(n, k), 4))[0] == GBA_BASE + DONOR + delta
            for k, n, delta in REFERENCES) and self.rom.read(DONOR, SIZE) == self.rom.source[VICTIM:VICTIM + SIZE]

    def apply(self):
        if self.active:
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
            return self.prepare()
        plan, rom = self.prepare(), self.rom
        cells = [(self.resources._pointer_at(n, k), delta) for k, n, delta in REFERENCES]
        if (any(rom.pointer(cell) != VICTIM + delta for cell, delta in cells)
                or rom.read(VICTIM, SIZE) != rom.source[VICTIM:VICTIM + SIZE]
                or rom.read(DONOR, SIZE) != rom.source[VICTIM:VICTIM + SIZE]):
            raise RomError('Reserved icon or its references were edited')
        references = {cell: VICTIM + delta for cell, delta in cells}
        for site, target in _words_into(rom.data, plan['owners']):
            if references.get(site) == target:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Reserved icon has an unreviewed live reference at {site:X}')
        with rom.transaction('Recover reviewed reserved duplicate icon'):
            self._authorize(VICTIM, VICTIM + SIZE)
            for cell, delta in cells:
                rom.write_pointer(cell, DONOR + delta)
            rom.recycle(VICTIM, VICTIM + SIZE)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        if any(not self.relocated(kind, species) for kind, species, _ in REFERENCES):
            return [{'severity': 'error', 'message': 'Reserved icon relocation or donor differs'}]
        for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette', 'icon'):
            for species in range(self.adapter.species_count):
                cell = self.resources._pointer_at(species, kind)
                pointer = struct.unpack('<I', self.rom.read(cell, 4))[0]
                if kind == 'icon' and species >= SOURCE_COUNT and MIRROR_BASE <= pointer < MIRROR_BASE + 0x02000000:
                    target = icon_offset(self.rom, species, pointer)
                    if VICTIM <= target and target + 512 <= VICTIM + SIZE:
                        continue
                else:
                    target = self.rom.pointer(cell)
                if kind == 'icon':
                    overlap = target < VICTIM + SIZE and VICTIM < target + SIZE
                elif VICTIM - 0x10000 <= target < VICTIM + SIZE and species not in (0, 1199):
                    asset = self.resources._asset(species, kind)
                    overlap = target < VICTIM + SIZE and VICTIM < target + asset['size']
                else:
                    overlap = VICTIM <= target < VICTIM + SIZE
                if overlap:
                    if kind != 'icon' and species >= SOURCE_COUNT:
                        asset = self.resources._asset(species, kind)
                        if any(VICTIM <= a == target and target + asset['size'] <= b <= VICTIM + SIZE
                               for a, b in self.rom.allocations):
                            continue
                    return [{'severity': 'error', 'message': 'Live image references retired reserved icon'}]
        return []
