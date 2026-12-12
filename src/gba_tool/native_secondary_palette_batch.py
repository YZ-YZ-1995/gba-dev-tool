"""Recover verified pointer-free intervals after a native secondary palette."""

from hashlib import sha256

from .compressed_map_rows import _references
from .native_shorter_lz_tail import MANIFEST, NativeShorterLzTailRecovery, _manifest
from .rom import GBA_BASE, RomError
from .table_compaction import _holes


class _SecondaryPaletteBatch(NativeShorterLzTailRecovery):
    manifest_format = 'native-secondary-palette-padding-batch-1'

    @classmethod
    def manifest(cls):
        return _manifest(MANIFEST.with_name(f'native_secondary_palette_batch_{cls.key}.json'),
                         cls.manifest_sha256)

    def prepare(self):
        if self._plan is not None:
            return self._plan
        manifest, rom = self.manifest(), self.rom
        source = rom.source
        fill_start, fill_end = manifest['fill']
        palette = manifest['loaded_palette']
        descriptor = palette['descriptor']
        pointer = int.from_bytes(source[descriptor + 8:descriptor + 12], 'little') - GBA_BASE
        owners = [tuple(span) for span in manifest['ranges']]
        if (manifest['format'] != self.manifest_format or manifest['source_sha256'] != rom.sha256
                or source[descriptor + 1] != 1 or palette['start'] != pointer + 192
                or palette['end'] != pointer + 416 or not 0 <= palette['end'] <= fill_start < fill_end <= len(source)
                or source[fill_start:fill_end] != b'\xFF' * (fill_end - fill_start)
                or owners != sorted(owners)
                or any(not (fill_start <= a < b <= fill_end and a % 4 == b % 4 == 0) for a, b in owners)
                or any(b > c for (_, b), (c, _) in zip(owners, owners[1:]))):
            raise RomError('Secondary palette batch original boundaries differ')
        typed = self.resources._source_intervals()
        if any(x < b and a < y for a, b in owners for x, y in typed):
            raise RomError('Secondary palette batch overlaps an original asset')
        for row in manifest['dependencies']:
            a, b = row['start'], row['end']
            if (not 0 <= a < b <= len(source) or any(x < b and a < y for x, y in owners)
                    or sha256(source[a:b]).hexdigest() != row['sha256']):
                raise RomError('Secondary palette batch original dependency differs')
        scoped = [dict(start=a, end=b) for a, b in owners]
        if any(_references(source, scoped)):
            raise RomError('Secondary palette batch has an incoming source word')
        self._plan = {'owners': owners, 'scoped': scoped}
        return self._plan

    @property
    def active(self):
        return any(a < y and x < b for a, b in self.manifest()['ranges'] for x, y in self.rom.recycled_ranges)

    def apply(self):
        rom = self.rom
        plan = self.prepare()
        if (self.active or sha256(rom.data).hexdigest() != self.manifest()['verified_working_sha256']
                or any(x < b and a < y for a, b in plan['owners'] for x, y in rom.allocations)):
            raise RomError('Secondary palette batch needs the reviewed working image')
        self._dependencies()
        if any(_references(rom.data, plan['scoped'])):
            raise RomError('Secondary palette batch has an incoming working word')
        with rom.transaction(f'Recover bounded padding after secondary palette {self.key}'):
            for start, end in plan['owners']:
                self._authorize(start, end)
                rom.recycle(start, end)
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return {'bytes': sum(b - a for a, b in plan['owners']), 'ranges': plan['owners']}

    def validate(self):
        if not self.active:
            return []
        try:
            rom = self.rom
            owners = self.prepare()['owners']
            self._dependencies()
            if not all(any(x <= a < b <= y for x, y in rom.recycled_ranges) for a, b in owners):
                raise RomError('Secondary palette batch is partially retired')
            if any(rom.read(a, b - a) != b'\xFF' * (b - a) for a, b in _holes(owners, rom.allocations)):
                raise RomError('Unallocated secondary palette batch padding is occupied')
        except (RomError, ValueError, IndexError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []


class NativeSecondaryPalette36F3Batch(_SecondaryPaletteBatch):
    key = '36f3'
    manifest_sha256 = 'c9a716b9fbb1ed012cf4afb71a179957135431d5a5b4043ed724d03f2347cc75'


class NativeSecondaryPalette3906Batch(_SecondaryPaletteBatch):
    key = '3906'
    manifest_sha256 = '18acb4acd50723428cc9d81c619e18bea382285712e643d6fe2f4d926330519b'


NEXT62_PALETTE_BATCHES = (NativeSecondaryPalette36F3Batch, NativeSecondaryPalette3906Batch)
