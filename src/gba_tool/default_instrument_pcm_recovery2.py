"""Share three additional proved native PCM waves and retire their safe interiors.

Only exact native-observed ToneData+4 fields change. Donors retain the original
PCM kind, loop policy and sample frequency; envelopes and all cry data stay as
before. The manifest enumerates the affected music/SFX songs and voicebanks.
"""
from bisect import bisect_right
from pathlib import Path
import hashlib,json,struct
from .icon_space_compaction import _references
from .resource_manager import TABLES
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256

MANIFEST=Path(__file__).with_name('data')/'default_instrument_pcm_recovery2.json'
MANIFEST_SHA='0a875bafe3e20f6cc61bf591b61a9c833bf9af0624461061bda2105e40a0e821'
_PLAN=None

def _sha(data):return hashlib.sha256(data).hexdigest()
def plan():
    global _PLAN
    if _PLAN is None:
        raw=MANIFEST.read_bytes()
        if _sha(raw)!=MANIFEST_SHA:raise RomError('Default instrument PCM batch2 manifest differs')
        _PLAN=json.loads(raw)
    return _PLAN

def _source(rom):
    if rom.sha256!=VERIFIED_SHA256 or plan()['source_sha256']!=VERIFIED_SHA256:
        raise RomError('Default instruments require the exact reviewed source')
    for row in plan()['rows']:
        wave,end=row['wave_header'],row['payload_end']
        a,b=row['retire_start'],row['retire_end']
        header=struct.unpack_from('<HHIII',rom.source,wave)
        if (header[0]!=0 or header[1] not in (0,0x4000) or not 0<=header[3]<header[4]
                or end!=wave+16+header[4] or (a,b)!=((wave+16+35)&~3,(end-32)&~3)
                or a%4 or b%4 or not wave+48<=a<b<=end-32
                or _sha(rom.source[wave:end])!=row['source_wave_sha256']):
            raise RomError('Reviewed native PCM header, boundaries or source bytes differ')
        donor=row['donor_wave'];donor_end=row['donor_payload_end']
        donor_header=struct.unpack_from('<HHIII',rom.source,donor)
        if (donor_header[:3]!=header[:3] or not 0<=donor_header[3]<donor_header[4]
                or donor_end!=donor+16+donor_header[4]
                or _sha(rom.source[donor:donor_end])!=row['donor_sha256']):
            raise RomError('Compatible native default PCM donor differs')
        for tone in row['tones']:
            at=tone['offset'];raw=bytes.fromhex(tone['source_hex'])
            if (rom.source[at:at+12]!=raw or raw[0]&0xC7
                    or struct.unpack_from('<I',raw,4)[0]!=GBA_BASE+wave):
                raise RomError('Native-observed PCM ToneData source field differs')
    for row in plan()['reference_words']:
        a,b=row['evidence_start'],row['evidence_end']
        if (row['site']%4==0 or not a<=row['site']<row['site']+4<=b or struct.unpack_from('<I',rom.source,row['site'])[0]!=row['value'] or _sha(rom.source[a:b])!=row['evidence_sha256']):
            raise RomError('PCM2 bounded native switch evidence differs')
    for row in plan()['reference_data']:
        if _sha(rom.source[row['start']:row['end']])!=row['sha256']:
            raise RomError('Default PCM batch2 typed reference evidence differs')

def authorize(rom):
    _source(rom)
    for row in plan()['rows']:
        spans=[(row['retire_start'],row['retire_end'])]+[(tone['offset']+4,tone['offset']+8) for tone in row['tones']]
        for a,b in spans:
            if not rom._writable(a,b):rom.authorize(a,b,'UE55 exact native default-instrument PCM recovery')

def recognized(rom):
    try:
        _source(rom)
        for row in plan()['rows']:
            wave,end=row['wave_header'],row['payload_end'];a,b=row['retire_start'],row['retire_end']
            if (not any(x<=a and b<=y for x,y in rom.recycled_ranges)
                    or rom.read(wave,a-wave)!=rom.source[wave:a]
                    or rom.read(b,end-b)!=rom.source[b:end]
                    or rom.read(row['donor_wave'],row['donor_payload_end']-row['donor_wave'])
                       !=rom.source[row['donor_wave']:row['donor_payload_end']]):return False
            cursor=a
            for x,y in sorted(rom.allocations):
                if y<=cursor:continue
                if x>=b:break
                stop=min(x,b)
                if stop>cursor and rom.read(cursor,stop-cursor)!=b'\xFF'*(stop-cursor):return False
                cursor=max(cursor,y)
            if cursor<b and rom.read(cursor,b-cursor)!=b'\xFF'*(b-cursor):return False
            for tone in row['tones']:
                before=bytes.fromhex(tone['source_hex'])
                if rom.read(tone['offset'],12)!=before[:4]+struct.pack('<I',GBA_BASE+row['donor_wave'])+before[8:]:return False
        return bool(plan()['rows'])
    except (ValueError,RomError,struct.error):return False

def owners(rom):
    return [(r['retire_start'],r['retire_end']) for r in plan()['rows']] if recognized(rom) else []

def approved_references(rom):
    return {t['offset']+4:GBA_BASE+r['donor_wave'] for r in plan()['rows'] for t in r['tones']} if recognized(rom) else {}

def _merge(spans):
    out=[]
    for a,b in sorted(set(spans)):
        if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:out.append((a,b))
    return out

def prepare(project):
    rom,resources=project.rom,project.resources
    _source(rom)
    source_images=resources._source_intervals();live_images=set()
    for kind in TABLES:
        for species in range(resources._species_count()):
            try:asset=resources._asset(species,kind)
            except (ValueError,RomError):
                if species not in (0,1199):raise
                continue
            live_images.add((asset['offset'],asset['offset']+asset['size']))
    for row in plan()['rows']:
        wave,end=row['wave_header'],row['payload_end']
        if (rom.read(wave,end-wave)!=rom.source[wave:end]
                or any(wave<y and x<end for x,y in rom.allocations+rom.recycled_ranges)
                or any(wave<y and x<end for x,y in source_images+list(live_images))):
            raise RomError('Default PCM batch2 wave is changed, allocated, retired or overlaps a live/source image')
        donor=row['donor_wave'];end_donor=row['donor_payload_end']
        if rom.read(donor,end_donor-donor)!=rom.source[donor:end_donor]:
            raise RomError('Default PCM batch2 donor was changed')
        if any(rom.read(t['offset'],12)!=bytes.fromhex(t['source_hex']) for t in row['tones']):
            raise RomError('Default PCM batch2 native ToneData was already edited')
    extra=[(row['start'],row['end']) for row in plan()['reference_data']]
    live_extra=[(a,b) for a,b in extra if rom.read(a,b-a)==rom.source[a:b]]
    for entry in plan()['current_scalar_data']:
        a,b=entry['start'],entry['end']
        if ((a,b) in rom.allocations and resources.adapter.species_offset('species')==a
                and b-a==resources._species_count()*28 and _sha(rom.read(a,b-a))==entry['sha256']):
            live_extra.append((a,b))
    spans=[(r['wave_header'],r['payload_end']) for r in plan()['rows']]
    known={t['offset']+4:r['wave_header'] for r in plan()['rows'] for t in r['tones']}
    for state,data,typed in (('source',rom.source,source_images+extra),('current',rom.data,list(live_images)+live_extra)):
        typed=_merge(typed);starts=[a for a,b in typed]
        for site,value in _references(data,spans):
            target=(value-GBA_BASE)&0x1FFFFFF
            if known.get(site)==target:continue
            if any(row['site']==site and row['value']==value and (state=='source' or rom.read(row['evidence_start'],row['evidence_end']-row['evidence_start'])==rom.source[row['evidence_start']:row['evidence_end']]) for row in plan()['reference_words']):continue
            i=bisect_right(starts,site)-1
            if i>=0 and site+4<=typed[i][1]:continue
            raise RomError(f'Default PCM batch2 has an unreviewed {state} incoming reference at 0x{site:X}')
    return {'owners':[(r['retire_start'],r['retire_end']) for r in plan()['rows']],
            'recovered_bytes':plan()['recovered_bytes']}

def validate(project):
    rom=project.rom
    if not any(any(x<r['retire_end'] and r['retire_start']<y for x,y in rom.recycled_ranges) for r in plan()['rows']):return []
    return [] if recognized(rom) else [{'severity':'error','message':'Default instrument PCM batch2 recovery: source edges, compatible donors, exact ToneData fields or retired owners differ'}]

def apply(project):
    if recognized(project.rom):return {'waves':len(plan()['rows']),'tone_fields':sum(len(r['tones']) for r in plan()['rows']),'recovered_bytes':plan()['recovered_bytes']}
    result=prepare(project);rom=project.rom;authorize(rom)
    with rom.transaction('Share three further reviewed native PCM waves and retire safe interiors'):
        for row in plan()['rows']:
            for tone in row['tones']:rom.write(tone['offset']+4,struct.pack('<I',GBA_BASE+row['donor_wave']))
        for a,b in result['owners']:rom.recycle(a,b)
        if validate(project):raise RomError('Default PCM batch2 recovery failed its exact post-install check')
    return {'waves':len(plan()['rows']),'tone_fields':sum(len(r['tones']) for r in plan()['rows']),
            'recovered_bytes':result['recovered_bytes'],'affected_songs':plan()['affected_songs']}
