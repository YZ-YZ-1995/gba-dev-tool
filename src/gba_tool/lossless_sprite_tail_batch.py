"""Keep original native image pointers and all output; retire proved LZ tails."""
from bisect import bisect_right
from pathlib import Path
from types import SimpleNamespace
import hashlib,json,struct,weakref

from .icon_space_compaction import _references
from .resource_manager import ResourceManager,TABLES,LAYOUT_KEYS
from .repacked_sprites15e78_recovery import _full
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256
from .species_addition import reference_map

MANIFEST=Path(__file__).with_name('data')/'lossless_sprite_tail_batch.json'
PAYLOAD=Path(__file__).with_name('data')/'lossless_sprite_tail_batch.bin'
MANIFEST_SHA='f35bc0eca06c9faca787d985ad76c513bb141aed9061e0c04e631567f433a154'
PAYLOAD_SHA='fa53d95e9e2f64ae74fe65f2f30ae5af866876753ac91dc8a4a84801a19b0815'
_PLAN=None
_PACKED=None
_SOURCE=weakref.WeakKeyDictionary()

def _sha(data):return hashlib.sha256(data).hexdigest()

def plan():
    global _PLAN,_PACKED
    if _PLAN is None:
        raw=MANIFEST.read_bytes();packed=PAYLOAD.read_bytes()
        if _sha(raw)!=MANIFEST_SHA or _sha(packed)!=PAYLOAD_SHA:
            raise RomError('Lossless sprite tail manifest or packed data differs')
        _PLAN=json.loads(raw);_PACKED=packed
    return _PLAN

def packed(row):
    plan()
    return _PACKED[row['blob_offset']:row['blob_offset']+row['packed_bytes']]

def _merge(spans):
    result=[]
    for a,b in sorted(set(map(tuple,spans))):
        if result and a<=result[-1][1]:result[-1]=(result[-1][0],max(result[-1][1],b))
        else:result.append((a,b))
    return result

def _contains(site,spans,starts):
    i=bisect_right(starts,site)-1
    return i>=0 and site+4<=spans[i][1]

def _layout(rom):
    result={}
    for kind,cells in reference_map(rom.source).items():
        values={struct.unpack('<I',rom.read(cell,4))[0]-GBA_BASE-delta for cell,delta in cells.items()}
        if len(values)!=1:raise RomError('Lossless sprite native table roots disagree')
        result[kind]=values.pop()
    return result

def _footprints(data,table,count):
    spans=[]
    for ident in range(count):
        value=struct.unpack_from('<I',data,table+ident*4)[0]
        if not GBA_BASE<=value<GBA_BASE+len(data):raise RomError('Native footprint root differs')
        spans.append((value-GBA_BASE,value-GBA_BASE+32))
    return spans

def _source(rom,resources=None):
    if rom.sha256!=VERIFIED_SHA256 or plan()['source_sha256']!=VERIFIED_SHA256:
        raise RomError('Lossless sprite tails require the exact reviewed source')
    if rom in _SOURCE:return _SOURCE[rom]
    if resources is None:
        resources=ResourceManager(rom,SimpleNamespace(id='ultimate-emerald-55',rom=rom))
    spans=resources._source_intervals()
    footprints=_footprints(rom.source,0xF47220,1200)
    extra=[]
    for entry in plan()['source_extra_data']:
        a,b=entry['start'],entry['end']
        if _sha(rom.source[a:b])!=entry['sha256']:raise RomError('Lossless sprite typed source origin differs')
        extra.append((a,b))
    known={};owners=[]
    for row in plan()['rows']:
        a,b=row['start'],row['end'];tail,end=row['tail'],row['tail_end'];payload=packed(row)
        original=rom.source[a:b]
        old_header,old_full,old_used=_full(original)
        new_header,new_full,new_used=_full(payload)
        if (a%4 or tail!=(a+len(payload)+3)&~3 or end!=b&~3 or not a<tail<end<=b
                or (a,b) not in spans or any(x<b and a<y and (x,y)!=(a,b) for x,y in spans+footprints)
                or _sha(original)!=row['source_sha256'] or _sha(payload)!=row['packed_sha256']
                or old_used!=b-a or new_used!=len(payload) or old_header!=new_header
                or (old_header,len(old_full),_sha(old_full))!=(row['declared_bytes'],row['full_output_bytes'],row['full_output_sha256'])
                or old_full!=new_full or row['bytes']!=end-tail):
            raise RomError('Lossless sprite owner, complete native output or four-aligned tail differs')
        for owner in row['owners']:
            kind,ident=owner['kind'],owner['species'];asset=resources._asset(ident,kind,source=True)
            cell=asset['pointer_offset']
            if ((asset['offset'],asset['size'],cell)!=(a,b-a,owner['source_cell'])
                    or rom.source[cell+4:cell+TABLES[kind]['stride']]!=bytes.fromhex(owner['metadata'])):
                raise RomError('Lossless sprite original table owner or sheet metadata differs')
            known[cell]=GBA_BASE+a
        owners.append((a,b))
    typed=_merge(spans+footprints+extra);starts=[a for a,b in typed]
    for site,value in _references(rom.source,owners):
        if known.get(site)==value or _contains(site,typed,starts):continue
        raise RomError(f'Lossless sprite has an unreviewed source incoming reference at 0x{site:X}')
    result=(spans,footprints,extra)
    _SOURCE[rom]=result
    return result

def authorize(rom, resources=None):
    _source(rom, resources)
    for row in plan()['rows']:
        a,b=row['start'],row['end']
        if not rom._writable(a,b):rom.authorize(a,b,'UE56 lossless original image recompression')

def prepare(project):
    rom,resources=project.rom,project.resources
    source_spans,source_footprints,extra=_source(rom,resources)
    # Reject changed owners before decoding the complete current resource set.
    for row in plan()['rows']:
        a,b=row['start'],row['end']
        if (rom.read(a,b-a)!=rom.source[a:b]
                or any(x<b and a<y for x,y in rom.allocations+rom.recycled_ranges)):
            raise RomError('Lossless sprite is edited, allocated or already retired')
        for owner in row['owners']:
            kind=owner['kind'];cell=resources._pointer_at(owner['species'],kind)
            if (rom.pointer(cell)!=a or rom.read(cell+4,TABLES[kind]['stride']-4)!=bytes.fromhex(owner['metadata'])):
                raise RomError('Lossless sprite current table owner or sheet metadata changed')
    layout=_layout(rom);count=resources._species_count();live_spans=set();live_known={}
    for kind in TABLES:
        for ident in range(count):
            try:asset=resources._asset(ident,kind)
            except (ValueError,RomError):
                if ident not in (0,1199):raise
                continue
            live_spans.add((asset['offset'],asset['offset']+asset['size']))
            live_known[asset['pointer_offset']]=GBA_BASE+asset['offset']
    footprints=_footprints(rom.data,layout['footprints'],count)
    known={}
    for row in plan()['rows']:
        a,b=row['start'],row['end']
        if (rom.read(a,b-a)!=rom.source[a:b] or any(x<b and a<y for x,y in rom.allocations+rom.recycled_ranges)
                or any(x<b and a<y and (x,y)!=(a,b) for x,y in list(live_spans)+footprints)):
            raise RomError('Lossless sprite is edited, overlapping, allocated or already retired')
        for owner in row['owners']:
            kind,ident=owner['kind'],owner['species'];cell=resources._pointer_at(ident,kind)
            if (rom.pointer(cell)!=a or rom.read(cell+4,TABLES[kind]['stride']-4)!=bytes.fromhex(owner['metadata'])):
                raise RomError('Lossless sprite current table owner or sheet metadata changed')
            old=owner['source_cell']
            if not any(x<old+4 and old<y for x,y in rom.allocations+rom.recycled_ranges):known[old]=GBA_BASE+a
        # Include every current alias, including new species sharing this resource.
        known.update({cell:target for cell,target in live_known.items() if target==GBA_BASE+a})
    current_extra=[(a,b) for a,b in extra if rom.read(a,b-a)==rom.source[a:b]]
    for entry in plan()['current_extra_data']:
        a,b=entry['start'],entry['end']
        if ((a,b) not in rom.allocations or resources.adapter.species_offset('species')!=a
                or b-a!=count*28 or _sha(rom.read(a,b-a))!=entry['sha256']):
            raise RomError('Lossless sprite current rooted scalar owner differs')
        current_extra.append((a,b))
    typed=_merge(list(live_spans)+footprints+current_extra);starts=[a for a,b in typed]
    owners=[(row['start'],row['end']) for row in plan()['rows']]
    for site,value in _references(rom.data,owners):
        if known.get(site)==value or _contains(site,typed,starts):continue
        raise RomError(f'Lossless sprite has an unreviewed current incoming reference at 0x{site:X}')
    return {'owners':owners,'tails':[(r['tail'],r['tail_end']) for r in plan()['rows']],
            'streams':len(plan()['rows']),'recovered_bytes':plan()['bytes']}

def recognized(rom):
    try:
        _source(rom);layout=_layout(rom)
        for row in plan()['rows']:
            a,b=row['start'],row['end'];tail,end=row['tail'],row['tail_end'];payload=packed(row)
            if (not any(x<=tail and end<=y for x,y in rom.recycled_ranges)
                    or rom.read(a,tail-a)!=payload+bytes(tail-a-len(payload))
                    or rom.read(end,b-end)!=rom.source[end:b]
                    or any(x<tail and a<y for x,y in rom.allocations)
                    or (end<b and any(x<b and end<y for x,y in rom.allocations))):
                return False
            cursor=tail
            for x,y in sorted(rom.allocations):
                if y<=cursor:continue
                if x>=end:break
                stop=min(x,end)
                if cursor<stop and rom.read(cursor,stop-cursor)!=b'\xff'*(stop-cursor):return False
                cursor=max(cursor,min(y,end))
            if cursor<end and rom.read(cursor,end-cursor)!=b'\xff'*(end-cursor):return False
            for owner in row['owners']:
                kind=owner['kind'];cell=layout[LAYOUT_KEYS[kind]]+owner['species']*TABLES[kind]['stride']
                if (rom.pointer(cell)!=a or rom.read(cell+4,TABLES[kind]['stride']-4)!=bytes.fromhex(owner['metadata'])):
                    return False
        return True
    except (ValueError,RomError,struct.error,IndexError):return False

def owners(rom):
    return [(r['tail'],r['tail_end']) for r in plan()['rows']] if recognized(rom) else []

def recognizes_resource(rom,kind,ident):
    return any(o['kind']==kind and o['species']==ident for r in plan()['rows'] for o in r['owners'])

def approved_references(rom,start,end):
    """Changed streams are exact source-derived compressed data, never pointers."""
    if not recognized(rom):return {}
    expected={}
    for row in plan()['rows']:
        payload=packed(row)
        for site,value in _references(payload,[(start,end)]):expected[row['start']+site]=value
    return expected

def validate(project):
    rom=project.rom
    if not any(any(x<r['tail_end'] and r['tail']<y for x,y in rom.recycled_ranges) for r in plan()['rows']):return []
    if not recognized(rom):
        return [{'severity':'error','message':'Lossless sprite tails: source-derived streams, original pointers, metadata or retired tail boundaries differ'}]
    return []

def apply(project):
    rom=project.rom
    if recognized(rom):return {'streams':len(plan()['rows']),'recovered_bytes':plan()['bytes']}
    result=prepare(project);authorize(rom)
    with rom.transaction('Losslessly recompress native images and retire aligned tails'):
        for row in plan()['rows']:
            a,tail=row['start'],row['tail'];payload=packed(row)
            rom.write(a,payload+bytes(tail-a-len(payload)))
            rom.recycle(tail,row['tail_end'])
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'streams':result['streams'],'recovered_bytes':result['recovered_bytes']}
