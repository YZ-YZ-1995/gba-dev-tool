"""Recover an independently owned, byte-identical original back image."""

import hashlib
import struct

from .learnset_recovery import _words_into
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset

VICTIM, DONOR, SIZE = 0xBFFAC4, 0xBFC570, 963
ENCODED_SHA = '272bce9379726b76421cd0b0f86121fdd182dde8d8ddc2e6fb0ea6779d6f3902'
DECODED_SHA = '3ee61c142221f54907a3f91c61240722444a1394f2ee6a23f259fa729c5ebf9a'
TILE_START, TILE_END, TILE_SITE, TILE_TARGET = 0x393B10, 0x395478, 0x394A01, 0xBFFBBF
TILE_ENCODED_SHA = 'a786f7e2f60686d7e4bc3f57ff9e814ce57988a8387c241711c3b3bb65ff1149'
TILE_DECODED_SHA = '829630a4b5a1b116348beb8bff000c0e5b1654c3d7b0377a9f56ec7261676ccf'
TILE_DESCRIPTOR = 0x3DFDE4
_SOURCE_PLAN = None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class SecondBackRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Back image recovery requires the exact verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source, resources = self.rom.source, self.resources
        victim = resources._asset(881, 'back_sprite', source=True)
        donor = resources._asset(875, 'back_sprite', source=True)
        if (victim['offset'] != VICTIM or donor['offset'] != DONOR or victim['size'] != SIZE
                or donor['size'] != SIZE or victim['data'] != donor['data']
                or victim['decoded'] != donor['decoded'] or _sha(victim['data']) != ENCODED_SHA
                or _sha(victim['decoded']) != DECODED_SHA):
            raise RomError('Reviewed back images differ')
        spans = resources._source_intervals()
        if ((VICTIM, VICTIM + SIZE) not in spans or any(
                a < VICTIM + SIZE and VICTIM < b and (a, b) != (VICTIM, VICTIM + SIZE)
                for a, b in spans)):
            raise RomError('Duplicate back image overlaps another source resource')
        decoded, consumed = _decode_lz77(source[TILE_START:TILE_END], 0x10000, allow_overrun=True)
        if (source[TILE_DESCRIPTOR:TILE_DESCRIPTOR + 4] != bytes.fromhex('01010000')
                or struct.unpack_from('<I', source, TILE_DESCRIPTOR + 4)[0] != GBA_BASE + TILE_START
                or consumed != TILE_END - TILE_START or len(decoded) != 16288
                or _sha(source[TILE_START:TILE_END]) != TILE_ENCODED_SHA
                or _sha(decoded) != TILE_DECODED_SHA
                or struct.unpack_from('<I', source, TILE_SITE)[0] != GBA_BASE + TILE_TARGET):
            raise RomError('Reviewed map tile data differs')
        references = {victim['pointer_offset']: VICTIM, TILE_SITE: TILE_TARGET}
        if dict(_words_into(source, [(VICTIM, VICTIM + SIZE)])) != references:
            raise RomError('Duplicate back image has unreviewed source references')
        _SOURCE_PLAN = {'owners': [(VICTIM, VICTIM + SIZE)], 'donor': DONOR, 'bytes': SIZE}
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
        cell = self.resources._pointer_at(881, 'back_sprite')
        if (rom.pointer(cell) != VICTIM or rom.read(VICTIM, SIZE) != rom.source[VICTIM:VICTIM + SIZE]
                or rom.read(DONOR, SIZE) != rom.source[DONOR:DONOR + SIZE]
                or rom.read(TILE_START, TILE_END - TILE_START) != rom.source[TILE_START:TILE_END]
                or rom.read(TILE_DESCRIPTOR, 8) != rom.source[TILE_DESCRIPTOR:TILE_DESCRIPTOR + 8]):
            raise RomError('Duplicate back image or evidence was edited')
        references = {cell: VICTIM, TILE_SITE: TILE_TARGET}
        for site, target in _words_into(rom.data, plan['owners']):
            if references.get(site) == target:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Duplicate back image has an unreviewed live reference at {site:X}')
        with rom.transaction('Recover reviewed duplicate back image'):
            self._authorize(VICTIM, VICTIM + SIZE)
            rom.write_pointer(cell, DONOR)
            rom.recycle(VICTIM, VICTIM + SIZE)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        donor = 0xD3F7D4 if any(a <= DONOR and DONOR + SIZE <= b for a, b in self.rom.recycled_ranges) else DONOR
        if self.rom.pointer(self.resources._pointer_at(881, 'back_sprite')) != donor:
            return [{'severity': 'error', 'message': 'Recovered back image pointer differs from donor'}]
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
                    overlaps = target < VICTIM + SIZE and VICTIM < target + 1024
                elif VICTIM - 0x10000 <= target < VICTIM + SIZE and species not in (0, 1199):
                    asset = self.resources._asset(species, kind)
                    overlaps = target < VICTIM + SIZE and VICTIM < target + asset['size']
                else:
                    overlaps = VICTIM <= target < VICTIM + SIZE
                if overlaps:
                    if species >= SOURCE_COUNT:
                        asset = self.resources._asset(species, kind)
                        if any(a <= target and target + asset['size'] <= b for a, b in self.rom.allocations):
                            continue
                    return [{'severity': 'error', 'message': 'Live image references retired duplicate back image'}]
        return []
