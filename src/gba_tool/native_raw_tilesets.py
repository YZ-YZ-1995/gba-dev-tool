"""Recover unused native tileset bytes by switching to the stock LZ loader."""
import hashlib
import json
from pathlib import Path
import struct

from .compressed_map_rows import _references
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MANIFEST = Path(__file__).with_name('data') / 'native_raw_tilesets.json'
MANIFEST_SHA = '0d7990b227e6efbe52fdf2a85330fb80e29468af2f9934d59a3340a54b348f14'
RAW_SIZE = 512 * 32
LOADERS = ((0x88C34, 0x88CBC), (0x88D50, 0x88D8C),
           (0x199A90, 0x199BF0), (0x2E7090, 0x2E7094))


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class NativeRawTilesetRecovery:
    def __init__(self, rom, adapter, resources, authorize_owned):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Tileset recovery needs the verified source ROM')
        self.rom, self.resources, self._authorize = rom, resources, authorize_owned
        raw = MANIFEST.read_bytes()
        if _sha(raw) != MANIFEST_SHA:
            raise RomError('Tileset recovery manifest fingerprint differs')
        self.manifest = json.loads(raw)
        self.rows = self.manifest['rows']
        self._plan = None

    def _layout_roots(self, row):
        descriptor, role = row['descriptor'], row['role']
        return {layout+16+4*role: GBA_BASE+descriptor
                for _, _, _, layout, *_ in row['maps']}

    def _stock_loaders(self):
        for a,b in LOADERS:
            if self.rom.read(a,b-a) != self.rom.source[a:b]:
                from .shared_tileset_windows import QUEUE, stock_queue_is_preserved
                if (a,b)==QUEUE and stock_queue_is_preserved(self.rom):
                    continue
                raise RomError('Stock raw and compressed tileset loaders differ')

    def prepare(self):
        if self._plan is not None:
            return self._plan
        r, protected = self.rom, self.resources._source_intervals()
        source = r.source
        owners, refs = [], set()
        if self.manifest['format'] != 'native-raw-tileset-recovery-1' or self.manifest['source_sha256'] != r.sha256:
            raise RomError('Tileset recovery source or format differs')
        for row in self.rows:
            a,t,b = row['start'],row['free_start'],row['end']
            descriptor, role = row['descriptor'],row['role']
            payload = bytes.fromhex(row['payload'])
            raw = source[a:a+RAW_SIZE]
            root = descriptor+4,GBA_BASE+a
            if (not a%4==t%4==b%4==0 or not a<t<b<=a+RAW_SIZE
                    or t-a!=len(payload) or b-t!=row['free_bytes']
                    or any(x<b and a<y for x,y in protected+owners)
                    or role not in (0,1) or source[descriptor:descriptor+2]!=bytes((0,role))
                    or _sha(source[descriptor:descriptor+24])!=row['descriptor_sha256']
                    or struct.unpack_from('<I',source,root[0])[0]!=root[1]
                    or _sha(raw)!=row['source_sha256'] or _sha(payload)!=row['payload_sha256']
                    or _decode_lz77(payload,RAW_SIZE)[0]!=raw):
                raise RomError('Tileset owner or lossless native LZ stream differs')
            roots = self._layout_roots(row)
            if not roots or any(struct.unpack_from('<I',source,at)[0]!=word for at,word in roots.items()):
                raise RomError('Native tileset layout roots differ')
            approved_root = False
            for ref in row['references']:
                key = ref['site'],ref['word']
                if ref['source_present']:
                    refs.add(key)
                if ref['type']=='native_tileset_graphics_root':
                    if approved_root or key!=root or not (ref['source_present'] and ref['live_present']):
                        raise RomError('Native graphics aggregate has another pointer')
                    approved_root = True
                    continue
                for old, present in ((True,ref['source_present']),(False,ref['live_present'])):
                    if not present:
                        continue
                    proof = next((x for x in ref['origins'] if x['source']==old),None)
                    at = key[0]
                    if (proof is None or not proof['start']<=at<=proof['end']-4
                        or old and _sha(source[proof['start']:proof['end']])!=proof['sha256']):
                        raise RomError('Native tileset coincidental word lacks its complete owner')
            if not approved_root:
                raise RomError('Native graphics owner lacks its incoming descriptor pointer')
            owners.extend(((a,b),(descriptor,descriptor+1)))
        if set(_references(source,self.rows))!=refs:
            raise RomError('Native tileset has another original incoming word')
        self._plan = {'owners':owners,'bytes':sum(row['free_bytes'] for row in self.rows)}
        return self._plan

    @property
    def active(self):
        r = self.rom
        return any(r.read(row['descriptor'],1)!=b'\0' or
                   any(a<row['end'] and row['free_start']<b for a,b in r.recycled_ranges)
                   for row in self.rows)

    def apply(self):
        plan = self.prepare()
        r = self.rom
        if self.active or _sha(r.data) not in self.manifest['verified_working_sha256']:
            raise RomError('Tileset recovery first install requires its exact reviewed working image')
        self._stock_loaders()
        live = {(x['site'],x['word']):x for row in self.rows for x in row['references'] if x['live_present']}
        if set(_references(r.data,self.rows))!=set(live):
            raise RomError('Tileset recovery found a new live incoming word')
        for entry in live.values():
            for proof in entry['origins']:
                if not proof['source'] and _sha(r.read(proof['start'],proof['end']-proof['start']))!=proof['sha256']:
                    raise RomError('Typed live tileset coincidental word differs')
        for row in self.rows:
            a,b,descriptor = row['start'],row['end'],row['descriptor']
            if (_sha(r.read(a,RAW_SIZE))!=row['source_sha256'] or
                _sha(r.read(descriptor,24))!=row['descriptor_sha256'] or
                any(x<b and a<y for x,y in r.allocations+r.recycled_ranges)):
                raise RomError('Tileset source raw bytes or descriptor already changed')
        with r.transaction('Losslessly compress two tilesets with the stock loader'):
            for a,b in plan['owners']:
                self._authorize(a,b)
            for row in self.rows:
                r.write(row['start'],bytes.fromhex(row['payload']))
                r.write(row['descriptor'],b'\x01')
                r.recycle(row['free_start'],row['end'])
            errors = self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return {'bytes':plan['bytes'],'maps':[
            {'descriptor':row['descriptor'],'role':row['role'],'free_start':row['free_start'],
             'end':row['end'],'map_count':len(row['maps'])}
            for row in self.rows
        ]}

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            self._stock_loaders()
            r = self.rom
            for row in self.rows:
                a,t,b,descriptor = row['start'],row['free_start'],row['end'],row['descriptor']
                if (r.read(descriptor,24)!=b'\x01'+r.source[descriptor+1:descriptor+24] or
                    _sha(r.read(a,t-a))!=row['payload_sha256'] or
                    not any(x<=t<b<=y for x,y in r.recycled_ranges) or
                    any(x<t and a<y for x,y in r.allocations) or
                    any(struct.unpack('<I',r.read(at,4))[0]!=word for at,word in self._layout_roots(row).items())):
                    raise RomError('Native tileset compressed owner, map root or retired tail differs')
        except (RomError, ValueError, IndexError, struct.error) as error:
            return [{'severity':'error','message':'Native raw tilesets: '+str(error)}]
        return []
