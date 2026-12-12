"""Retire three exact 16-byte gaps between already-retired native icon owners.

The source icon/OAM/animation/reader bounds identify padding. FF is a required
unchanged-content check, never the reason this space is granted ownership.
"""
from pathlib import Path
import hashlib,json,struct
from . import legacy_static_icon_compaction3 as legacy
from .icon_space_compaction import _references
from .resource_manager import TABLES
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256

MANIFEST=Path(__file__).with_name('data')/'legacy_icon_padding_recovery.json'
MANIFEST_SHA='93331fdd1374bf15b2774bb9793ff7cdcf27de4ac00502de3faa0ec48b6ac9f8'
_PLAN=None

def _sha(data):return hashlib.sha256(data).hexdigest()

def plan():
    global _PLAN
    if _PLAN is None:
        raw=MANIFEST.read_bytes()
        if _sha(raw)!=MANIFEST_SHA:raise RomError('Legacy icon padding manifest differs')
        _PLAN=json.loads(raw)
    return _PLAN

def _source(rom):
    manifest=plan()
    if (rom.sha256!=VERIFIED_SHA256 or manifest['source_sha256']!=VERIFIED_SHA256
            or manifest['legacy3_manifest_sha256']!=legacy.MANIFEST_SHA):
        raise RomError('Legacy icon padding requires the exact source and batch-3 manifest')
    legacy._source(rom)
    source=rom.source
    for window in manifest['native_windows']:
        if _sha(source[window['start']:window['end']])!=window['sha256']:
            raise RomError('Native two-frame icon reader evidence differs')
    # The actual constructor supplies a square 32x32 OAM record; the native
    # shape/size lookup therefore selects exactly 512 bytes per frame.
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
    source_rows={species:row for row in legacy.plan()['rows'] for species in row['species']}
    for row in manifest['rows']:
        a,b=row['start'],row['end']
        if b-a!=16 or source[a:b]!=b'\xFF'*16 or _sha(source[a:b])!=row['sha256']:
            raise RomError('Exact source icon padding contents differ')
        for side in ('left','right'):
            owner=row[side];registered=source_rows.get(owner['species'])
            at=owner['start']
            if (registered is None or registered['offset']!=at or owner['end']!=at+1024
                    or registered['source_sha256']!=owner['sha256']
                    or _sha(source[at:at+1024])!=owner['sha256']
                    or struct.unpack_from('<I',source,TABLES['icon']['offset']+owner['species']*4)[0]!=GBA_BASE+at):
                raise RomError('Padding adjacency to complete original icon owners differs')
        if row['left']['end']!=a or row['right']['start']!=b:
            raise RomError('Padding is not the exact gap between native icon bounds')

def authorize(rom):
    _source(rom)
    for row in plan()['rows']:
        a,b=row['start'],row['end']
        if not rom._writable(a,b):rom.authorize(a,b,'UE55 exact padding between retired legacy icons')

def _installed(rom):
    # This verifies all 39 destinations, C-tag current icon cells, complete
    # registered compressed streams, retired raw owners and the native helper.
    if len(legacy.approved_references(rom))!=sum(len(row['species']) for row in legacy.plan()['rows']):
        raise RomError('Padding requires the complete installed legacy icon batch 3')

def recognized(rom):
    try:
        _source(rom);_installed(rom)
        return all(any(a<=row['start'] and row['end']<=b for a,b in rom.recycled_ranges)
                   for row in plan()['rows'])
    except (ValueError,RomError,struct.error):return False

def owners(rom):
    return [(row['start'],row['end']) for row in plan()['rows']] if recognized(rom) else []

def prepare(project):
    rom,resources=project.rom,project.resources
    _source(rom);_installed(rom)
    if legacy.validate(project):raise RomError('Installed legacy icon first-frame validation failed')
    gaps=[(row['start'],row['end']) for row in plan()['rows']]
    source_spans=resources._source_intervals()
    live_spans=set()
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
    # No typed-byte exception is needed or granted: any incoming literal into
    # the gap through any of the six ROM mirror high bytes keeps the gate shut.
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
        if not recognized(rom):raise RomError('exact padding retirement or complete legacy batch differs')
        # Once retired, legal later allocations can cross these gaps. Every
        # changed byte must belong to an explicit live allocation; the project
        # validator remains responsible for each new asset/code owner.
        for row in plan()['rows']:
            a,b=row['start'],row['end']
            for at in range(a,b):
                if rom.read(at,1)!=b'\xFF' and not any(x<=at<y for x,y in rom.allocations):
                    raise RomError('retired padding changed without an owned allocation')
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Legacy icon padding recovery: '+str(error)}]

def apply(project):
    if recognized(project.rom):
        errors=validate(project)
        if errors:raise RomError(errors[0]['message'])
        return {'gaps':3,'recovered_bytes':48}
    result=prepare(project);authorize(project.rom)
    with project.rom.transaction('Retire exact padding between reviewed legacy icon owners'):
        for a,b in result['owners']:project.rom.recycle(a,b)
        errors=validate(project)
        if errors:raise RomError(errors[0]['message'])
    return {'gaps':len(result['owners']),'recovered_bytes':result['recovered_bytes']}
