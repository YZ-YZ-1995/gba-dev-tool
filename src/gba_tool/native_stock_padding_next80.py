"""Reclaim only the reviewed stock map event padding on next79."""

from .compressed_map_rows import _references
from .duplicate_map_next87_recovery import prior_padding_guard
from .native_shorter_lz_tail import MANIFEST, _manifest, _sha
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes


DATA = MANIFEST.with_name('native_map_event_padding_next80.json')
DATA_SHA256 = '5a61b021b44c20645a7f170fa7001bf3c53ec3fd1e2b22c59e6161bec943adcd'


class NativeMapEventPaddingNext80Recovery:
    release = 'Next80'
    baseline = 'next79'

    @staticmethod
    def manifest():
        return _manifest(DATA, DATA_SHA256)

    def __init__(self, rom, adapter, resources, authorize_owned):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError(f'{self.release} map padding needs the verified source ROM')
        self.rom, self.resources, self._authorize = rom, resources, authorize_owned
        self._plan = None

    @property
    def active(self):
        return any(a < end and start < b for start, end, _, _ in self.manifest()['windows']
                   for a, b in self.rom.recycled_ranges)

    @staticmethod
    def _references(data, windows):
        return set(_references(data, [dict(start=a - 8, end=b + 8) for a, b in windows]))

    def _check_neighbors(self, image, *, source=False):
        field = 'source_sha256' if source else 'sha256'
        for row in self.manifest()['dependencies']:
            start, end = row['start'], row['end']
            data = image[start:end]
            if not source:
                data = prior_padding_guard(self.rom, start, end, data)
            if _sha(data) != row[field]:
                raise RomError(f'{self.release} map padding guard at 0x{start:X} differs')

    def prepare(self):
        if self._plan is not None:
            return self._plan
        manifest = self.manifest()
        source = self.rom.source
        intervals = self.resources._source_intervals()
        if (manifest['format'] != 'native-map-event-padding-batch-1'
                or manifest['source_sha256'] != self.rom.sha256):
            raise RomError(f'{self.release} map padding manifest differs from its source')
        windows = []
        for start, end, lower, upper in manifest['windows']:
            if (not 0 <= lower <= start < end <= upper <= len(source)
                    or (start | end) & 3 or any(source[lower:upper])
                    or any(a < end and start < b for a, b in intervals)
                    or windows and start < windows[-1][1] + 16):
                raise RomError(f'{self.release} map padding source span at 0x{start:X} differs')
            windows.append((start, end))
        self._check_neighbors(source, source=True)
        if self._references(source, windows):
            raise RomError(f'{self.release} map padding has an unclassified source pointer')
        self._plan = {'owners': windows, 'bytes': sum(b - a for a, b in windows),
                      'largest': max(b - a for a, b in windows), 'maps': manifest['maps']}
        return self._plan

    def apply(self):
        plan = self.prepare()
        rom = self.rom
        image = rom.data
        occupied = rom.allocations + rom.recycled_ranges + [(a, b) for a, b, _ in rom.free_ranges]
        if (_sha(image) != self.manifest()['verified_working_sha256']
                or any(a < end and start < b for start, end in plan['owners'] for a, b in occupied)):
            raise RomError(f'{self.release} map padding needs the exact reviewed {self.baseline} image')
        self._check_neighbors(image)
        if self._references(image, plan['owners']):
            raise RomError(f'{self.release} map padding has an unclassified live pointer')
        with rom.transaction(f"Recover {len(plan['owners'])} bounded stock map event padding spans"):
            for start, end in plan['owners']:
                self._authorize(start, end)
                rom.recycle(start, end)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            rom = self.rom
            windows = self.prepare()['owners']
            self._check_neighbors(rom.data)
            if not all(any(a <= start < end <= b for a, b in rom.recycled_ranges) for start, end in windows):
                raise RomError(f'{self.release} map padding was only partially recycled')
            if any(rom.read(a, b - a) != b'\xFF' * (b - a) for a, b in _holes(windows, rom.allocations)):
                raise RomError(f'Unallocated {self.release} map padding bytes are occupied')
        except (RomError, ValueError, IndexError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []


NEXT80_STOCK_PADDING = (NativeMapEventPaddingNext80Recovery,)
