"""Reclaim the aligned tails of five closed native sprite streams losslessly."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import struct

from .icon_space_compaction import _references
from .repacked_sprites15e78_recovery import _full
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes


MANIFEST = Path(__file__).with_name('data') / 'stock_sprite_tails_next52.json'
MANIFEST_SHA256 = 'f2106ad14ab162bc34ce2b6dfc67038b8307fae17fc05df43e764aeb7e889903'
SPECIES = {'front_sprite': (272, 322, 465), 'back_sprite': (53, 719)}


def _sha(data):
    return sha256(data).hexdigest()


@lru_cache(maxsize=3)
def _rows(path=MANIFEST, fingerprint=MANIFEST_SHA256):
    data = path.read_bytes()
    if _sha(data) != fingerprint:
        raise RomError('Stock battle sprite tails manifest differs')
    manifest = json.loads(data)
    if (manifest['format'] != 'verified-stock-sprite-tails-1'
            or manifest['source_sha256'] != VERIFIED_SHA256):
        raise RomError('Stock battle sprite tails source differs')
    return manifest['rows']


def _packed(row):
    return bytes.fromhex(row['encoded']).ljust(row['tail'] - row['start'], b'\0')


def _origins(row, key):
    if key in row:
        return row[key]
    return (row['reference'],)


class StockSpriteTailRecovery:
    rows = staticmethod(_rows)

    def __init__(self, rom, adapter, resources, authorize):
        self.rom, self.resources, self._authorize = rom, resources, authorize
        self._prepared = None

    def prepare(self):
        if self._prepared is not None:
            return self._prepared
        rom = self.rom
        if rom.sha256 != VERIFIED_SHA256 or self.resources.rom is not rom:
            raise RomError('Stock sprite tails need the exact original ROM')
        spans = self.resources._source_intervals()
        owners = []
        expected = {}
        for row in self.rows():
            a, b, t, e = (row[k] for k in ('start', 'end', 'tail', 'tail_end'))
            source = rom.source[a:b]
            encoded = bytes.fromhex(row['encoded'])
            orig_lim, orig_data, orig_size = _full(source)
            data = self.resources._asset(row['species'], row['kind'], source=True)
            if (not a < t < e <= b or a % 4 or t != (a + len(encoded) + 3) & ~3 or e != b & ~3
                    or (a, b) not in spans or any(x < b and a < y and (x, y) != (a, b) for x, y in spans)
                    or (data['offset'], data['size'], data['pointer_offset']) != (a, b-a, row['source_cell'])
                    or rom.source[row['source_cell']+4:row['source_cell']+8].hex() != row['meta']
                    or _sha(source) != row['source_sha256'] or _sha(orig_data) != row['decoded_sha256']
                    or orig_size != len(source) or _full(encoded) != (orig_lim, orig_data, len(encoded))):
                raise RomError('Stock battle sprite original stream, native data or overlap differs')
            owners.append((a, b))
            expected[row['source_cell']] = GBA_BASE + a
            for ref in _origins(row, 'source_refs'):
                if (not ref['start'] <= ref['site'] <= ref['end'] - 4
                        or _sha(rom.source[ref['start']:ref['end']]) != ref['sha256']):
                    raise RomError('Stock sprite source mirror-word evidence changed')
                expected[ref['site']] = ref['word']
        if dict(_references(rom.source, sorted(owners))) != expected:
            raise RomError('Stock sprite tails have an unreviewed source word')
        self._prepared = {'owners': owners, 'bytes': sum(r['tail_end']-r['tail'] for r in self.rows())}
        return self._prepared

    @property
    def active(self):
        return any(a < row['tail_end'] and row['tail'] < b
                   for a, b in self.rom.recycled_ranges for row in self.rows())

    def _live(self, row):
        rom = self.rom
        cell = self.resources._pointer_at(row['species'], row['kind'])
        if (rom.pointer(cell) != row['start']
                or rom.read(cell+4, 4).hex() != row['meta']
                or any(not ref['start'] <= ref['site'] <= ref['end'] - 4
                       or _sha(rom.read(ref['start'], ref['end']-ref['start'])) != ref['sha256']
                       for ref in _origins(row, 'current_refs'))):
            raise RomError('Stock sprite native table or mirror-word evidence changed')
        return cell

    def apply(self):
        rom = self.rom
        plan = self.prepare()
        expected = {}
        for row in self.rows():
            a, b = row['start'], row['end']
            cell = self._live(row)
            if (rom.read(a, b-a) != rom.source[a:b]
                    or any(x < b and a < y for x, y in rom.allocations + rom.recycled_ranges)):
                raise RomError('Stock sprite stream changed or overlaps an existing owner')
            expected[cell] = GBA_BASE + a
            expected.update((ref['site'], ref['word']) for ref in _origins(row, 'current_refs'))
        if dict(_references(rom.data, sorted(plan['owners']))) != expected:
            raise RomError('Stock sprite tails have an unreviewed live word')
        with rom.transaction(f'Losslessly reclaim {len(self.rows())} stock battle sprite tails'):
            for row in self.rows():
                a, b = row['start'], row['end']
                self._authorize(a, b)
                rom.write(a, _packed(row))
                rom.recycle(row['tail'], row['tail_end'])
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            rom = self.rom
            for row in self.rows():
                a, b, t, e = (row[k] for k in ('start', 'end', 'tail', 'tail_end'))
                self._live(row)
                if (not any(x <= t < e <= y for x, y in rom.recycled_ranges)
                        or any(x < t and a < y or x < b and e < y for x, y in rom.allocations)
                        or rom.read(a, t-a) != _packed(row) or rom.read(e, b-e) != rom.source[e:b]
                        or any(rom.read(x, y-x) != b'\xff' * (y-x) for x, y in _holes([(t, e)], rom.allocations))):
                    raise RomError('Stock sprite packed content or tail ownership differs')
        except (IndexError, ValueError, RomError, struct.error) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
