"""Pack six overlapping native secondary tilesets through the stock DMA queues."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct

from .compressed_map_rows import _references
from .compressed_static_icons import _bl
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

MANIFEST = Path(__file__).with_name('data') / 'shared_tileset_windows.json'
MANIFEST_SHA = 'b2d5709ee25dcefade490f58290bbeef5c2669e0d8cbdeea36937cb6e7f40a58'
START, END = 0x367BA0, 0x36EF80
QUEUE = (0x199A90, 0x199BF0)
CALLS = (0x199ABC, 0x199B2A)
ALLOCATE, BIOS_LZ, NATIVE_LZ = 0xB38, 0x2E7090, 0x199BC0
WINDOW_BYTES = 0x4000


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _entry(directory):
    return _assemble([
        # Select only six exact aligned ROM addresses. The usual input and
        # output registers survive untouched on the stock tail-call path.
        ('ldr', 2, GBA_BASE+directory), ('h', 0x1A83, 0x2B18), ('b', 2, 'stock'),
        ('h', 0x2203, 0x4213), ('b', 1, 'stock'),
        # Allocate the same-sized buffer the original loader would use.
        ('h', 0xB5F0, 0x0004, 0x2080, 0x01C0, 0x6008), *_call(GBA_BASE+ALLOCATE),
        ('h', 0x2800), ('b', 0, 'return'),
        ('h', 0x0005, 0x0006, 0x2706),
        ('label', 'chunk'),
        # r4/r5/r6/r7 are directory, next output, result base and count.
        ('h', 0xCC01, 0x0029), *_call(GBA_BASE+BIOS_LZ),
        ('h', 0x1F22, 0x6810, 0x6802, 0x0A12, 0x18AD, 0x3F01), ('b', 1, 'chunk'),
        ('h', 0x0030),
        ('label', 'return'), ('h', 0xBCF0, 0xBC02, 0x4708),
        ('label', 'stock'), ('ldr', 3, GBA_BASE+NATIVE_LZ+1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


@lru_cache(maxsize=1)
def _data():
    raw = MANIFEST.read_bytes()
    if _sha(raw)!=MANIFEST_SHA:
        raise RomError('Shared tileset recovery manifest differs')
    return json.loads(raw)


def _patched_queue(source, code):
    start,end = QUEUE
    native = bytearray(source[start:end])
    for at in CALLS:
        offset=at-start
        if native[offset:offset+4]!=_bl(at,NATIVE_LZ):
            raise RomError('Native tileset queue call site differs')
        native[offset:offset+4]=_bl(at,code)
    return bytes(native)


def stock_queue_is_preserved(rom):
    """Two reviewed selectors leave every ordinary request on the stock path."""
    manifest=_data()
    code,directory=manifest['code'],manifest['directory']
    entry=_entry(directory)
    start,end=QUEUE
    return (rom.read(start,end-start)==_patched_queue(rom.source,code)
            and rom.read(code,len(entry))==entry)


class SharedTilesetWindowsRecovery:
    def __init__(self, rom, adapter, resources, authorize_owned):
        if rom.sha256!=VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Shared tileset recovery needs the verified source ROM')
        self.rom,self.resources,self._authorize=rom,resources,authorize_owned
        self.manifest=_data()
        self._plan=None

    def _writes(self):
        m=self.manifest
        writes={at:_bl(at,m['code']) for at in CALLS}
        for i,bank in enumerate(m['banks']):
            descriptor=bank['descriptor']
            writes[descriptor]=b'\x01\x01\x00\x00'+struct.pack('<I',GBA_BASE+m['directory']+4*i)
        for row in m['saved']:
            writes[row['pointer']]=struct.pack('<I',GBA_BASE+row['destination'])
        return writes

    @staticmethod
    def _layout_pointer(bank):
        return GBA_BASE+bank['descriptor']

    @property
    def active(self):
        return (any(self.rom.read(at,4)!=self.rom.source[at:at+4] for at in CALLS)
                or any(a<END and START<b for a,b in self.rom.recycled_ranges))

    def prepare(self):
        if self._plan is not None:
            return self._plan
        m,r=self.manifest,self.rom
        s=r.source
        stop=m['free_start']
        data=bytes.fromhex(m['payload'])
        if (m['format']!='shared-native-tileset-windows-1' or m['source_sha256']!=r.sha256
            or not START<stop<END or len(data)!=stop-START or stop%4
            or _sha(s[START:END])!=m['owner_sha256'] or _sha(data)!=m['payload_sha256']
            or any(a<END and START<b for a,b in self.resources._source_intervals())):
            raise RomError('Shared native tileset storage differs')
        _patched_queue(s,m['code'])
        code,directory=m['code'],m['directory']
        entry=_entry(directory)
        if (not START<=code<=stop-len(entry) or data[code-START:code-START+len(entry)]!=entry
            or not START<=directory<=stop-44 or directory%4):
            raise RomError('Shared native tileset selector or directory differs')

        units=[]
        for i,chunk in enumerate(m['chunks']):
            x,y,a,b=(chunk[k] for k in ('start','end','destination','destination_end'))
            if (not START<=x<y<=END or not START<=a<b<=stop or a%4 or b%4
                or struct.unpack_from('<I',data,directory-START+4*i)[0]!=GBA_BASE+a
                or _decode_lz77(data[a-START:b-START],WINDOW_BYTES)[0]!=s[x:y]):
                raise RomError('Shared native tileset chunk is not lossless')
            units.append((x,y))
        if len(units)!=11 or units[0][0]!=START or units[-1][1]!=END or any(
            left[1]!=right[0] for left,right in zip(units,units[1:])
        ):
            raise RomError('Shared native tileset chunk boundaries differ')

        refs=set()
        for i,bank in enumerate(m['banks']):
            a,descriptor=bank['start'],bank['descriptor']
            if (s[descriptor:descriptor+4]!=b'\x00\x01\x00\x00'
                or struct.unpack_from('<I',s,descriptor+4)[0]!=GBA_BASE+a
                or (units[i][0],units[i+5][1])!=(a,a+WINDOW_BYTES) or not bank['maps']
                or any(struct.unpack_from('<I',s,layout+20)[0]!=self._layout_pointer(bank)
                       for _,_,_,layout,*_ in bank['maps'])):
                raise RomError('Shared native tileset has invalid layout roots')
            refs.add((descriptor+4,GBA_BASE+a))
        if len(m['banks'])!=6:
            raise RomError('Shared native tileset directory does not have six windows')
        for row in m['saved']:
            at,a,b,x=(row[k] for k in ('pointer','start','end','destination'))
            if (not START<=a<b<=END or not START<=x<=stop-(b-a) or x%4
                or struct.unpack_from('<I',s,at)[0]!=GBA_BASE+a
                or data[x-START:x-START+b-a]!=s[a:b]):
                raise RomError('A neighboring native graphics or palette owner was altered')
            refs.add((at,GBA_BASE+a))
        typed=set()
        for ref in m['references']:
            site,word=ref['site'],ref['word']
            if ref['type']!='typed_non_pointer':
                if (site,word) not in refs or not ref['source_present'] or not ref['live_present']:
                    raise RomError('Shared tileset contains an unowned source pointer')
                continue
            if ref['source_present']:
                typed.add((site,word))
            for proof in ref['origins']:
                x,y=proof['start'],proof['end']
                if not x<=site<=y-4 or proof['source'] and _sha(s[x:y])!=proof['sha256']:
                    raise RomError('Shared tileset coincidental word lacks its exact owner')
        if set(_references(s,[dict(start=START,end=END)]))!=refs|typed:
            raise RomError('Shared tileset has another original incoming word')
        writes=self._writes()
        self._plan={'owners':[(START,END)]+[(at,at+len(raw)) for at,raw in writes.items()],
                    'bytes':END-stop,'writes':writes,'payload':data}
        return self._plan

    def apply(self):
        p=self.prepare()
        m,r=self.manifest,self.rom
        if self.active or _sha(r.data)!=m['before_sha256']:
            raise RomError('Shared tileset first install requires the exact reviewed working image')
        if (r.read(START,END-START)!=r.source[START:END]
            or any(a<END and START<b for a,b in r.allocations+r.recycled_ranges)):
            raise RomError('Shared tileset is edited or allocated')
        live={(x['site'],x['word']):x for x in m['references'] if x['live_present']}
        if set(_references(r.data,[dict(start=START,end=END)]))!=set(live):
            raise RomError('Shared native tileset has another live incoming word')
        for ref in live.values():
            for proof in ref['origins']:
                a,b=proof['start'],proof['end']
                if not proof['source'] and _sha(r.read(a,b-a))!=proof['sha256']:
                    raise RomError('Shared native tileset live typed owner changed')
        with r.transaction('Losslessly pack six overlapping secondary tilesets'):
            for a,b in p['owners']:
                self._authorize(a,b)
            for at,raw in p['writes'].items():
                r.write(at,raw)
            r.write(START,p['payload'])
            r.recycle(m['free_start'],END)
            errors=self.validate()
            if errors:
                raise RomError(errors[0]['message'])
        return {'bytes':p['bytes'],'maps':m['banks'],'relocated_native_resources':m['saved']}

    def validate(self):
        if not self.active:
            return []
        try:
            p,m,r=self.prepare(),self.manifest,self.rom
            stop=m['free_start']
            if (not stock_queue_is_preserved(r)
                or r.read(START,stop-START)!=p['payload']
                or not any(a<=stop<END<=b for a,b in r.recycled_ranges)
                or any(a<stop and START<b for a,b in r.allocations)
                or any(r.read(at,len(raw))!=raw for at,raw in p['writes'].items())):
                raise RomError('Shared native tileset storage, hooks or retired tail differs')
            for bank in m['banks']:
                if any(struct.unpack('<I',r.read(layout+20,4))[0]!=self._layout_pointer(bank)
                       for _,_,_,layout,*_ in bank['maps']):
                    raise RomError('Shared native tileset no longer owns its source maps')
        except (RomError, ValueError, IndexError, struct.error) as error:
            return [{'severity':'error','message':'Shared tileset windows: '+str(error)}]
        return []
