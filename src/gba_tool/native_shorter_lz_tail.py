"""Retire bytes after the complete stock animation stream and before its next owner."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from .compressed_map_rows import _references
from .resources import _decode_lz77
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes


START, END = 0xF69790, 0xF6E1D0
FRAME = 0xF66880
MANIFEST = Path(__file__).with_name('data')/'native_shorter_lz_tail.json'
MANIFEST_SHA = 'ab1f19968ab5d32d3191258da7f81b9f41348a0682863e265b8eb977476bdf81'


def _sha(data):
    return sha256(data).hexdigest()


@lru_cache(maxsize=2)
def _manifest(path=MANIFEST, signature=MANIFEST_SHA):
    raw = path.read_bytes()
    if _sha(raw) != signature:
        raise RomError('Stock LZ tail manifest differs')
    return json.loads(raw)


class NativeShorterLzTailRecovery:
    start, end = START, END
    manifest_format = 'native-shorter-LZ-stock-tail-1'
    manifest = staticmethod(_manifest)
    recovery_label = 'Recover the unused stock graphics suffix'

    def __init__(self, rom, adapter, resources, authorize_owned):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Stock LZ tail recovery needs the verified source')
        self.rom, self.resources, self._authorize = rom, resources, authorize_owned
        self._plan = None

    def prepare(self):
        if self._plan is not None:
            return self._plan
        m,r = self.manifest(),self.rom
        source = r.source
        start,end = self.start,self.end
        if (m['format'] != self.manifest_format or m['source_sha256'] != r.sha256
                or m['range'] != [start,end] or _sha(source[start:end]) != m['retained_source_sha256']
                or any(a<end and start<b for a,b in self.resources._source_intervals())):
            raise RomError('Stock LZ tail source ownership differs')
        self._check_original_asset(source,m)
        for row in m['dependencies']:
            a,b = row['start'],row['end']
            if not (a<b<=start or end<=a<b) or _sha(source[a:b]) != row.get('source_sha256',row['sha256']):
                raise RomError('Stock LZ tail loader or next owner source differs')
        old, live = {}, {}
        for row in m['references']:
            a,b,site = row['start'],row['end'],row['site']
            if not 0 <= a <= site <= b-4 < len(source)-3:
                raise RomError('Stock LZ tail word crosses its typed data origin')
            if row['source'] and _sha(source[a:b]) != row['sha256']:
                raise RomError('Stock LZ tail original typed data hash differs')
            (old if row['source'] else live)[(site,row['word'])] = row
        if self._references(source) != set(old):
            raise RomError('Stock LZ tail has an unclassified original incoming word')
        self._plan = {'owners':[(start,end)],'live':live}
        return self._plan

    def _check_original_asset(self,source,manifest):
        decoded, consumed = _decode_lz77(source[FRAME:self.start],27520,allow_overrun=True)
        if (consumed != manifest['active_frame_consumed'] or FRAME+consumed != self.start-2
                or len(decoded) != 27520 or _sha(decoded) != manifest['active_frame_sha256']):
            raise RomError('Stock animation stream does not end before the proposed tail')

    def _references(self,data):
        return set(_references(data,[dict(start=self.start,end=self.end)]))

    @property
    def active(self):
        return any(a<self.end and self.start<b for a,b in self.rom.recycled_ranges)

    def _dependencies(self, rows=None):
        for row in self.manifest()['dependencies'] if rows is None else rows:
            a,b = row['start'],row['end']
            if _sha(self.rom.read(a,b-a)) != row['sha256']:
                raise RomError('Stock animation loader or neighboring stream changed')

    def apply(self):
        r,m = self.rom,self.manifest()
        start,end = self.start,self.end
        expected = self.prepare()['live']
        if (self.active or _sha(r.data) != m['verified_working_sha256']
                or any(a<end and start<b for a,b in r.allocations)):
            raise RomError('Stock LZ tail install needs the exact reviewed working image')
        self._dependencies()
        if self._references(r.data) != set(expected):
            raise RomError('Stock LZ tail has an unclassified live incoming word')
        for row in expected.values():
            a,b = row['start'],row['end']
            if _sha(r.read(a,b-a)) != row['sha256']:
                raise RomError('Stock LZ tail live typed data hash differs')
        with r.transaction(f'{self.recovery_label} at {start:06X}'):
            self._authorize(start,end)
            r.recycle(start,end)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return {'bytes':end-start,'start':start,'end':end}

    def validate(self):
        if not self.active:
            return []
        try:
            rom = self.rom
            self.prepare()
            self._dependencies()
            if not any(a<=self.start<self.end<=b for a,b in rom.recycled_ranges):
                raise RomError('Stock LZ tail is partially retired')
            if any(rom.read(a,b-a) != b'\xFF'*(b-a)
                   for a,b in _holes([(self.start,self.end)],rom.allocations)):
                raise RomError('Unallocated stock graphics suffix bytes are occupied')
        except (RomError,ValueError,IndexError) as error:
            return [{'severity':'error','message':'Stock LZ tail: '+str(error)}]
        return []


class NativeRawTilesetSuffixRecovery(NativeShorterLzTailRecovery):
    start, end = 0x37EA48, 0x37F250
    manifest_format = 'native-retained-raw-tileset-suffix-1'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_raw_tileset_suffix.json'),
                         'fa335d8f4048936ddd4bd84a3c56305192d4d108fae36a68bdbd0bdfa1053dac')

    def _check_original_asset(self,source,manifest):
        if source[0x3DFC5C:0x3DFC64] != bytes.fromhex('0000000048AA3708') or self.start != 0x37AA48+512*32:
            raise RomError('Stock primary tileset does not end before the proposed suffix')


class NativeTilesetCallbackGapRecovery(NativeShorterLzTailRecovery):
    start, end = 0x37F274, 0x37FF00
    manifest_format = 'native-retained-tileset-callback-gap-1'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_tileset_callback_gap.json'),
                         '99a2fe3ab2fecd1e6966a970e36107a99a8527ac7f6938bde975aa2994b9815b')

    def _check_original_asset(self,source,manifest):
        if source[self.start:0x3825F0] != b'\xFF'*(0x3825F0-self.start) or source[0x3825F0] != 0:
            raise RomError('Native tileset callback and following asset padding differ')

    def _dependencies(self):
        extended = NativeTilesetExtendedGapRecovery
        if not any(a<=extended.start<extended.end<=b for a,b in self.rom.recycled_ranges):
            super()._dependencies()
            return
        # The second owner guards both remaining sides of the original fence.
        rows = [row for row in self.manifest()['dependencies'] if row['start'] != self.end]
        super()._dependencies(rows + extended.manifest()['dependencies'])


class NativeStockBackgroundTailRecovery(NativeShorterLzTailRecovery):
    start, end = 0xF7B10C, 0xF7B950
    manifest_format = 'native-retained-stock-background-tail-1'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_stock_background_tail.json'),
                         'eb6005fae75b3e70d82c9ce699d27b24eb2dd5aab5f7af9b17cc6111c0223f89')

    def _check_original_asset(self,source,manifest):
        frame = 0xF7A800
        decoded, consumed = _decode_lz77(source[frame:self.start],13440,allow_overrun=True)
        if (frame+consumed != self.start or consumed != manifest['active_frame_consumed']
                or len(decoded) != 13440 or _sha(decoded) != manifest['active_frame_sha256']):
            raise RomError('Stock battle terrain LZ does not end before the proposed suffix')


class NativeTilesetExtendedGapRecovery(NativeShorterLzTailRecovery):
    start, end = 0x381A00, 0x3825F0
    manifest_format = 'native-extended-tileset-gap-1'

    @staticmethod
    def manifest():
        return _manifest(MANIFEST.with_name('native_tileset_extended_gap.json'),
                         '1d86ed19f8e476f57c55e6a9286cef7bca6a0a57ebe2c60b1780e0347e8d6124')

    def _check_original_asset(self,source,manifest):
        if source[self.start:self.end] != b'\xFF'*(self.end-self.start) or source[self.end] != 0:
            raise RomError('Extended tileset callback padding differs')

    def _dependencies(self):
        super()._dependencies()
        for owner in (NativeTilesetCallbackGapRecovery,NativeStockBackgroundTailRecovery):
            if not any(a<=owner.start<owner.end<=b for a,b in self.rom.recycled_ranges):
                raise RomError('Extended tileset gap requires its original preceding recoveries')
