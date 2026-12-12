"""Retire two exact 4-byte gaps between complete, retired native icon owners."""
from pathlib import Path
import hashlib,json,struct
from . import legacy_static_icon_compaction4 as fourth
from . import legacy_static_icon_compaction5 as fifth
from . import legacy_static_icon_compaction6 as sixth
from .icon_space_compaction import _references
from .resource_manager import TABLES
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256

MANIFEST=Path(__file__).with_name('data')/'legacy_icon_padding_recovery6.json'
MANIFEST_SHA='43109fb3708c6d42c0c76fa6842343f755ce52cb8c6aa331e60932b91b94c2ad'
_PLAN=None
_BATCHES={4:fourth,5:fifth,6:sixth}


def _sha(data):return hashlib.sha256(data).hexdigest()


def plan():
    global _PLAN
    if _PLAN is None:
        raw=MANIFEST.read_bytes()
        if _sha(raw)!=MANIFEST_SHA:raise RomError('Legacy icon padding 6 manifest differs')
        _PLAN=json.loads(raw)
    return _PLAN


def _source(rom):
    manifest=plan()
    if rom.sha256!=VERIFIED_SHA256 or manifest['source_sha256']!=VERIFIED_SHA256:
        raise RomError('Legacy icon padding 6 requires the exact source')
    if (len(manifest['rows'])!=2 or manifest['recovered_bytes']!=8
            or {(row['start'],row['end']) for row in manifest['rows']}
               !={(0xBF5148,0xBF514C),(0xBF6158,0xBF615C)}):
        raise RomError('Legacy icon padding 6 geometry differs')
    for number,batch in _BATCHES.items():
        if manifest['legacy_manifest_sha256'].get(str(number))!=batch.MANIFEST_SHA:
            raise RomError('Legacy icon padding 6 adjacent batch manifest differs')
        batch._source(rom)
    source=rom.source
    for window in manifest['native_windows']:
        if _sha(source[window['start']:window['end']])!=window['sha256']:
            raise RomError('Native two-frame icon reader evidence differs')
    oam=source[0x57C570:0x57C578]
    index=((oam[3]>>6)<<1)+((oam[1]>>6)<<3)
    if index!=4 or struct.unpack_from('<H',source,0x57C5F0+index)[0]!=512:
        raise RomError('Native icon dimensions or transfer size differ')
    for number in range(5):
        animation=struct.unpack_from('<I',source,0x57C5B4+4*number)[0]-GBA_BASE
        words=struct.unpack_from('<3I',source,animation)
        if (tuple(word&0xFFFF for word in words[:2]) not in ((0,1),(0,0))
                or words[2]!=0xFFFE):
            raise RomError('Native icon animation can access an unreviewed frame')
    for row in manifest['rows']:
        a,b=row['start'],row['end']
        if b-a!=4 or source[a:b]!=b'\xFF'*4 or _sha(source[a:b])!=row['sha256']:
            raise RomError('Exact source icon padding contents differ')
        for side in ('left','right'):
            owner=row[side];batch=_BATCHES.get(owner['batch'])
            matches=[] if batch is None else [entry for entry in batch.plan()['rows']
                      if entry['offset']==owner['start'] and owner['species'] in entry['species']]
            at=owner['start']
            if (len(matches)!=1 or owner['end']!=at+1024
                    or matches[0]['source_sha256']!=owner['sha256']
                    or _sha(source[at:at+1024])!=owner['sha256']
                    or struct.unpack_from('<I',source,TABLES['icon']['offset']+owner['species']*4)[0]!=GBA_BASE+at):
                raise RomError('Padding adjacency to complete original icon owners differs')
        if row['left']['end']!=a or row['right']['start']!=b:
            raise RomError('Padding is not the exact gap between native icon bounds')


def authorize(rom):
    _source(rom)
    for row in plan()['rows']:
        a,b=row['start'],row['end']
        if not rom._writable(a,b):rom.authorize(a,b,'UE55 exact padding between retired native icon owners')


def _installed(rom):
    for batch in _BATCHES.values():
        if len(batch.approved_references(rom))!=sum(len(row['species']) for row in batch.plan()['rows']):
            raise RomError('Padding requires complete installed legacy icon batches 4, 5 and 6')


def _free_bytes_ff(rom):
    # A complete registered allocation may cross a gap. Bytes outside all
    # allocations must remain the explicit FF written by recycle.
    return all(rom.read(at,1)==b'\xFF' or any(a<=at<b for a,b in rom.allocations)
               for row in plan()['rows'] for at in range(row['start'],row['end']))


def recognized(rom):
    try:
        _source(rom);_installed(rom)
        return (all(any(a<=row['start'] and row['end']<=b for a,b in rom.recycled_ranges)
                    for row in plan()['rows']) and _free_bytes_ff(rom))
    except (ValueError,RomError,struct.error):return False


def owners(rom):
    return [(row['start'],row['end']) for row in plan()['rows']] if recognized(rom) else []


def prepare(project):
    rom,resources=project.rom,project.resources
    _source(rom);_installed(rom)
    if any(batch.validate(project) for batch in _BATCHES.values()):
        raise RomError('Installed legacy icon first-frame validation failed')
    gaps=[(row['start'],row['end']) for row in plan()['rows']]
    source_spans=resources._source_intervals();live_spans=set()
    for kind in TABLES:
        for species in range(resources._species_count()):
            try:asset=resources._asset(species,kind)
            except (ValueError,RomError):
                if species not in (0,1199):raise
                continue
            live_spans.add((asset['offset'],asset['offset']+asset['size']))
    for row in plan()['rows']:
        a,b=row['start'],row['end']
        if (rom.read(a,b-a)!=rom.source[a:b]
                or any(a<y and x<b for x,y in rom.allocations+rom.recycled_ranges)
                or any(a<y and x<b for x,y in source_spans+list(live_spans))):
            raise RomError('Icon padding is edited, allocated, retired or overlaps a source/live asset')
        for side in ('left','right'):
            owner=row[side];span=(owner['start'],owner['end'])
            if (span not in source_spans or any(x<span[1] and span[0]<y and (x,y)!=span for x,y in source_spans)
                    or not any(x<=span[0] and span[1]<=y for x,y in rom.recycled_ranges)):
                raise RomError('Adjacent full native icon is not a uniquely owned, retired resource')
    for state,data in (('source',rom.source),('current',rom.data)):
        reference=next(iter(_references(data,gaps)),None)
        if reference is not None:
            raise RomError(f'Icon padding has an unreviewed {state} reference at 0x{reference[0]:X}')
    return {'owners':gaps,'recovered_bytes':sum(b-a for a,b in gaps)}


def validate(project):
    rom=project.rom
    if not any(any(a<row['end'] and row['start']<b for a,b in rom.recycled_ranges)
               for row in plan()['rows']):return []
    try:
        if not recognized(rom):raise RomError('exact padding retirement, complete adjacent batches or FF bytes differ')
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Legacy icon padding recovery 6: '+str(error)}]


def apply(project):
    if recognized(project.rom):return {'gaps':2,'recovered_bytes':8}
    result=prepare(project);authorize(project.rom)
    with project.rom.transaction('Retire two exact 4-byte gaps between complete native icon owners'):
        for a,b in result['owners']:project.rom.recycle(a,b)
        errors=validate(project)
        if errors:raise RomError(errors[0]['message'])
    return {'gaps':len(result['owners']),'recovered_bytes':result['recovered_bytes']}
