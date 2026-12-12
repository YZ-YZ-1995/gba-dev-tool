"""Recover a duplicate back image after auditing all GBA ROM mirrors."""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset

VICTIM, DONOR, SIZE, SPECIES = 0xBE8554, 0xBE10BC, 811, 1052
DIGEST = 'c398850722c3885c3a49098a948a81aa9a8ac51c535ad49020c3e066857664e1'
# Each music interval is bounded by independently addressed M4A tracks.
TRACKS = (
    (0x8FD680, 0x8FD6C8, 0x8FD6D0, (0x8FD6C0,)),
    (0x919085, 0x9191A7, 0x9194F0, (0x919145,)),
    (0x91CE72, 0x91D187, 0x91E4EC, (0x91CE9A, 0x91CEEC, 0x91CF15)),
    (0x938CB2, 0x938F95, 0x9397FC, (0x938CC0,)),
    (0x94CDCA, 0x94D2D0, 0x94DDC0, (0x94CE28,)),
    (0x94D2D0, 0x94D65B, 0x94DDC4, (0x94D32D,)),
    (0x95912C, 0x959754, 0x95A6E0, (0x95954D,)),
    (0x988B2A, 0x9890C3, 0x989B4C, (0x98906D,)),
    (0x943E89, 0x943FF9, 0x944254, (0x943F22,)),
    (0x938474, 0x9385CF, 0x9397EC, (0x9384DB,)),
    (0x943D4D, 0x943E89, 0x944250, (0x943D87,)),
)
SAMPLE = (0x7FC6A4, 0x7FD12F, 0xF48CDC, 0x7FC9F7)
_SOURCE_PLAN = None


def _refs(data):
    """Find all aligned and unaligned addresses in the 08/0A/0C ROM mirrors."""
    for bank in (8, 10, 12):
        needle = bytes([bank])
        pos = -1
        while (pos := data.find(needle, pos + 1)) >= 0:
            if pos < 3:
                continue
            word = int.from_bytes(data[pos - 3:pos + 1], 'little')
            if bank * 0x1000000 + VICTIM <= word < bank * 0x1000000 + VICTIM + SIZE:
                yield pos - 3, word


class MirrorMusicBackRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Mirror music recovery requires the exact verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source = self.rom.source
        asset = self.resources._asset(SPECIES, 'back_sprite', source=True)
        donor = self.resources._asset(1045, 'back_sprite', source=True)
        spans = self.resources._source_intervals()
        if (asset['offset'] != VICTIM or asset['size'] != SIZE or donor['offset'] != DONOR
                or donor['size'] != SIZE or asset['data'] != donor['data']
                or asset['decoded'] != donor['decoded']
                or hashlib.sha256(asset['data']).hexdigest() != DIGEST
                or (VICTIM, VICTIM + SIZE) not in spans
                or any(a < VICTIM + SIZE and VICTIM < b and (a, b) != (VICTIM, VICTIM + SIZE)
                       for a, b in spans)):
            raise RomError('Mirror music duplicate ownership differs')
        refs = {asset['pointer_offset']: GBA_BASE + VICTIM}
        for start, end, cell, sites in TRACKS:
            if struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start:
                raise RomError('Mirror music track pointer differs')
            for site in sites:
                # The addresses straddle a note/wait and the M4A VOL command;
                # neither command has a four-byte address operand.
                if not start <= site < site + 4 <= end or source[site + 2] != 0xBE:
                    raise RomError('Mirror music track event evidence differs')
                refs[site] = struct.unpack_from('<I', source, site)[0]
        start, end, cell, site = SAMPLE
        header = struct.unpack_from('<HHIII', source, start)
        from .cries import bdpcm_size
        if (struct.unpack_from('<I', source, cell)[0] != GBA_BASE + start
                or header[:4] != (1, 0, 10764288, 0)
                or start + 16 + bdpcm_size(header[4] + 1) != end
                or not start + 16 <= site < site + 4 <= end):
            raise RomError('Mirror music sample evidence differs')
        refs[site] = struct.unpack_from('<I', source, site)[0]
        if dict(_refs(source)) != refs:
            raise RomError('Mirror music duplicate has unreviewed source references')
        _SOURCE_PLAN = {'owners': [(VICTIM, VICTIM + SIZE)], 'bytes': SIZE, 'refs': refs}
        return _SOURCE_PLAN

    @property
    def active(self):
        return any(a <= VICTIM and VICTIM + SIZE <= b for a, b in self.rom.recycled_ranges)

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            if self.validate():
                raise RomError('Mirror music recovery is already invalid')
            return plan
        cell = self.resources._pointer_at(SPECIES, 'back_sprite')
        if (rom.pointer(cell) != VICTIM or rom.read(VICTIM, SIZE) != rom.source[VICTIM:VICTIM + SIZE]
                or rom.read(DONOR, SIZE) != rom.source[DONOR:DONOR + SIZE]):
            raise RomError('Mirror music duplicate or donor was edited')
        references = {cell: GBA_BASE + VICTIM}
        for start, end, refcell, sites in TRACKS:
            if rom.read(start, end-start) != rom.source[start:end] or rom.read(refcell, 4) != rom.source[refcell:refcell+4]:
                raise RomError('Mirror music track was edited')
            references.update((site, plan['refs'][site]) for site in sites)
        start, end, refcell, site = SAMPLE
        if rom.read(start, end-start) != rom.source[start:end] or rom.read(refcell, 4) != rom.source[refcell:refcell+4]:
            raise RomError('Mirror music sample was edited')
        references[site] = plan['refs'][site]
        for at, word in _refs(rom.data):
            if references.get(at) == word:
                continue
            dead = any(a <= at and at + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < at + 4 and at < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f'Mirror music duplicate has an unreviewed live reference at {at:X}')
        with rom.transaction('Recover duplicate back sprite with verified mirror references'):
            self._authorize(VICTIM, VICTIM + SIZE)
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
                or self.rom.pointer(self.resources._pointer_at(SPECIES, 'back_sprite')) != DONOR):
            return [{'severity': 'error', 'message': 'Recovered mirror music donor or pointer differs'}]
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
                if not VICTIM - 0x10000 <= start < VICTIM + SIZE:
                    continue
                if kind != 'icon':
                    size = self.resources._asset(species, kind)['size']
                end = start + size
                if start < VICTIM + SIZE and VICTIM < end:
                    if species >= SOURCE_COUNT and any(
                            VICTIM <= a <= start and end <= b <= VICTIM + SIZE
                            for a, b in self.rom.allocations):
                        continue
                    return [{'severity': 'error', 'message': 'Unowned image overlaps recovered mirror music back'}]
        return []
