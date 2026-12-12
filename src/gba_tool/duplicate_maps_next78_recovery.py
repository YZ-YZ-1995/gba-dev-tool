"""Share byte-identical native metatile grids and reclaim duplicate copies."""

from hashlib import sha256
import struct

from .compressed_map_rows import _references
from .native_champions_mega_pickup import MAP_GROUPS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes


# Dimensions, digest, canonical owner, then duplicate owners. Each owner is
# (map group, map number, header offset, metatile grid offset).
GROUPS = (
    ((11, 8), '50deb49ef212cc13b10167c264e9b7621230fc819aff97a777ad252d96a05a9f',
     (35, 23, 0xA081FC, 0xA08220), (
         (37, 4, 0xA7E038, 0xA7E05C),
         (37, 8, 0xACE4C4, 0xACE4E8),
         (37, 21, 0xAD1FA0, 0xAD1FC4),
         (37, 25, 0xAD83D4, 0xAD83F8),
         (37, 42, 0xAE142C, 0xAE1450),
         (37, 45, 0xAE2E90, 0xAE2EB4),
         (37, 48, 0xAE2FF4, 0xAE3018),
         (37, 81, 0xAE5020, 0xAE5044),
     )),
    ((14, 9), '28f89733d39305ee0ff72c950d72f3229542b156976ed9582dc1fb67e6243474',
     (37, 0, 0xA7C620, 0xA7C644), (
         (37, 20, 0xAD1148, 0xAD116C),
         (37, 34, 0xADEB9C, 0xADEBC0),
         (37, 44, 0xAE2A90, 0xAE2AB4),
         (37, 47, 0xAE4EA0, 0xAE4EC4),
         (37, 49, 0xAE5858, 0xAE587C),
     )),
    ((8, 7), '1438f9601ae52fb55e9051762a03d28919b5b64b088b7431bc845ec88ce91326',
     (15, 5, 0x483AB4, 0x459750), ((37, 118, 0x9F67A0, 0x9F67C4),)),
)


def _word(data, at):
    return struct.unpack_from('<I', data, at)[0]


def _layout(data, owner, dimensions, target):
    group, number, header, start = owner
    table = _word(data, MAP_GROUPS + group * 4) - GBA_BASE
    layout = start + dimensions[0] * dimensions[1] * 2
    if (not 0 <= table + number * 4 <= len(data) - 4
            or _word(data, table + number * 4) != GBA_BASE + header
            or _word(data, header) != GBA_BASE + layout
            or struct.unpack_from('<II', data, layout) != dimensions
            or _word(data, layout + 12) != GBA_BASE + target):
        raise RomError(f'Duplicate map {group}:{number} layout differs')
    return layout + 12


def _rows(groups=GROUPS):
    for dimensions, _, canonical, duplicates in groups:
        size = dimensions[0] * dimensions[1] * 2
        for owner in duplicates:
            start = owner[3]
            yield start, start + size, canonical[3]


class DuplicateMapsNext78Recovery:
    groups = GROUPS

    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Duplicate maps require the verified source ROM')
        self.rom = rom
        self.resources = resources
        self._authorize = authorize
        self._plan = None

    def _false_refs(self, data):
        return {}

    def prepare(self):
        if self._plan is not None:
            return self._plan
        source = self.rom.source
        roots = self._check_maps(source, installed=False)
        spans = sorted((start, end) for start, end, _ in _rows(self.groups))
        for start, end in spans:
            if any(a < end and start < b for a, b in self.resources._source_intervals()):
                raise RomError(f'Duplicate map at 0x{start:X} overlaps source art')
        if dict(_references(source, [dict(start=a, end=b) for a, b in spans])) != roots | self._false_refs(source):
            raise RomError('Duplicate maps have unreviewed source references')
        self._plan = {
            'owners': spans + [(site, site + 4) for site in sorted(roots)],
            'spans': spans,
            'bytes': sum(end - start for start, end in spans),
        }
        return self._plan

    @property
    def active(self):
        return any(a < end and start < b for start, end, _ in _rows(self.groups)
                   for a, b in self.rom.recycled_ranges)

    def _check_maps(self, data, *, installed):
        roots = {}
        for dimensions, digest, canonical, duplicates in self.groups:
            size = dimensions[0] * dimensions[1] * 2
            donor = canonical[3]
            _layout(data, canonical, dimensions, donor)
            tiles = data[donor:donor + size]
            if sha256(tiles).hexdigest() != digest:
                raise RomError(f'Canonical map grid at 0x{donor:X} differs')
            for owner in duplicates:
                start = owner[3]
                site = _layout(data, owner, dimensions, donor if installed else start)
                if not installed and data[start:start + size] != tiles:
                    raise RomError(f'Duplicate map grid at 0x{start:X} differs')
                roots[site] = GBA_BASE + start
        return roots

    def apply(self):
        plan = self.prepare()
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        rom = self.rom
        roots = self._check_maps(rom.data, installed=False)
        if any(a < end and start < b for start, end in plan['spans']
               for a, b in rom.allocations + rom.recycled_ranges):
            raise RomError('Duplicate map grid overlaps a live allocation or previously reclaimed interval')
        if dict(_references(rom.data, [dict(start=a, end=b) for a, b in plan['spans']])) != roots | self._false_refs(rom.data):
            raise RomError('Duplicate maps have unreviewed live references')
        with rom.transaction('Share identical native map grids and reclaim duplicate copies'):
            for start, end, donor in _rows(self.groups):
                site = end + 12
                self._authorize(start, end)
                self._authorize(site, site + 4)
                rom.write_pointer(site, donor)
                rom.recycle(start, end)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        rom = self.rom
        try:
            spans = self.prepare()['spans']
            self._check_maps(rom.data, installed=True)
            if any(not any(a <= start < end <= b for a, b in rom.recycled_ranges)
                   for start, end in spans):
                raise RomError('Duplicate map grid ownership is incomplete')
            holes = _holes(spans, rom.allocations)
            if any(rom.read(a, b - a) != b'\xFF' * (b - a) for a, b in holes):
                raise RomError('Unallocated duplicate map space contains live bytes')
            # Newly allocated resources may use the liberated intervals. A literal
            # still addressing an unallocated part has no live resource owner.
            false_refs = self._false_refs(rom.data)
            for site, value in _references(rom.data, [dict(start=a, end=b) for a, b in holes]):
                if false_refs.get(site) == value:
                    continue
                if not any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges):
                    raise RomError(f'Unallocated duplicate map space is referenced at 0x{site:X}')
                if any(a < site + 4 and site < b for a, b in rom.allocations):
                    raise RomError(f'Unallocated duplicate map space is referenced at 0x{site:X}')
        except (RomError, ValueError, struct.error) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
