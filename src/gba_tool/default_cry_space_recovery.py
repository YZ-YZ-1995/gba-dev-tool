"""Explicit native-cry sharing for the optional complete battle-art candidate.

Only fingerprinted, fully audited encoded interiors are retired. The normal
and reverse descriptors keep using an existing native cry; no player or mixer
hook is installed. The separate manifest lists every affected old species.
"""
from bisect import bisect_right
import hashlib
import json
from pathlib import Path
import struct

from .cries import TONE_TABLES, TONE_COUNT, bdpcm_size
from .icon_space_compaction import _references
from .resource_manager import TABLES
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MANIFEST = Path(__file__).with_name('data') / 'default_cry_space_recovery.json'
MANIFEST_SHA = '3c48bbf3c5501ba7653bfaa46e84333c8fa35a7a8ed397f0cff5c0221d66b96d'
_PLAN = None
_CHECKED_SOURCE = None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def plan():
    global _PLAN
    if _PLAN is None:
        raw = MANIFEST.read_bytes()
        if _sha(raw) != MANIFEST_SHA:
            raise RomError('Default cry retirement manifest differs')
        _PLAN = json.loads(raw)
    return _PLAN


def _source(rom):
    global _CHECKED_SOURCE
    if rom.source is _CHECKED_SOURCE:
        return
    if rom.sha256 != VERIFIED_SHA256 or plan()['source_sha256'] != VERIFIED_SHA256:
        raise RomError('Default cries require the reviewed source ROM')
    for row in plan()['rows']:
        start, end = row['retire_start'], row['retire_end']
        if (start % 4 or end % 4 or not row['wave_header']+16 <= start < end <= row['logical_end']
                or _sha(rom.source[start:end]) != row['source_sha256']
                or _sha(rom.source[row['wave_header']:row['logical_end']])
                != row['source_header_and_logical_payload_sha256']):
            raise RomError('Default cry source ownership differs')
        for record in row['tone_records']:
            at = record['record_offset']
            if (at != TONE_TABLES[int(record['reverse'])] + record['index']*12
                    or not 0 <= record['index'] < TONE_COUNT
                    or rom.source[at:at+12] != bytes.fromhex(record['source_record_hex'])
                    or struct.unpack_from('<I',rom.source,at+4)[0] != GBA_BASE+row['wave_header']):
                raise RomError('Default cry source descriptor differs')
    donor = plan()['default_donor_cry_id']
    for reverse, table in enumerate(TONE_TABLES):
        if rom.source[table+donor*12:table+(donor+1)*12] != bytes.fromhex(plan()['default_donor_tones'][reverse]):
            raise RomError('Default cry donor differs')
    for entry in plan()['reference_data']:
        if _sha(rom.source[entry['start']:entry['end']]) != entry['sha256']:
            raise RomError('Default cry typed-data evidence differs')
    _CHECKED_SOURCE = rom.source


def authorize(rom):
    _source(rom)
    for row in plan()['rows']:
        start,end = row['retire_start'],row['retire_end']
        if not rom._writable(start,end):
            rom.authorize(start,end,'UE55 explicitly reviewed retired native cry interior')
        for record in row['tone_records']:
            at=record['record_offset']
            if not rom._writable(at,at+12):
                rom.authorize(at,at+12,'UE55 explicitly reviewed shared native cry descriptor')


def _merged(spans):
    out=[]
    for a,b in sorted(set(spans)):
        if out and a <= out[-1][1]:
            out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:
            out.append((a,b))
    return out


def _contains(site,spans,starts):
    index=bisect_right(starts,site)-1
    return index >= 0 and site+4 <= spans[index][1]


def recognized(rom):
    try:
        _source(rom)
        if not plan()['music_sfx_incoming_closed']:
            return False
        for row in plan()['rows']:
            start,end = row['retire_start'],row['retire_end']
            if (not any(a <= start and end <= b for a,b in rom.recycled_ranges)
                    or rom.read(row['wave_header'],start-row['wave_header']) != rom.source[row['wave_header']:start]
                    or rom.read(end,row['physical_reader_end']-end) != rom.source[end:row['physical_reader_end']]):
                return False
            for record in row['tone_records']:
                if rom.read(record['record_offset'],12) != bytes.fromhex(plan()['default_donor_tones'][int(record['reverse'])]):
                    return False
        return bool(plan()['rows'])
    except (ValueError,RomError,struct.error):
        return False


def approved_tone(rom,index,reverse):
    """Exact additional descriptor edits for CryManager's original-slot check."""
    return (type(reverse) is bool and recognized(rom)
            and any(record['index']==index and record['reverse']==reverse
                    for row in plan()['rows'] for record in row['tone_records']))


def retired_source_wave(rom,offset,size):
    """Allow historical source-only decoding; current species select the donor."""
    return (recognized(rom) and any(row['wave_header']==offset
            and size in (bdpcm_size(row['native_count']),bdpcm_size(row['native_count']+1))
            for row in plan()['rows']))


def owners(rom):
    """Retired exact interiors for SourceSpaceRecovery's source-owner ledger."""
    return ([(row['retire_start'],row['retire_end']) for row in plan()['rows']]
            if recognized(rom) else [])


def prepare(project):
    rom,resources=project.rom,project.resources
    _source(rom)
    if not plan()['music_sfx_incoming_closed']:
        raise RomError('Cry ToneData incoming references are not fully reviewed; optional retirement is not installable')
    if not plan().get('music_sfx_incoming_closed',False):
        raise RomError('Optional default-cry retirement still lacks complete tone-table incoming-reference closure')
    rows=plan()['rows']
    source_images=resources._source_intervals()
    live_images=set()
    for kind in TABLES:
        for species in range(resources._species_count()):
            try:
                asset=resources._asset(species,kind)
            except (ValueError,RomError):
                if species not in (0,1199):
                    raise
                continue
            live_images.add((asset['offset'],asset['offset']+asset['size']))
    for row in rows:
        start,end=row['retire_start'],row['retire_end']
        at=row['wave_header']
        if (rom.read(at,row['logical_end']-at) != rom.source[at:row['logical_end']]
                or any(a<end and start<b for a,b in rom.allocations+rom.recycled_ranges)
                or any(a<end and start<b for a,b in source_images+list(live_images))):
            raise RomError('A retired cry is changed, allocated or overlaps a live image')
        for record in row['tone_records']:
            if rom.read(record['record_offset'],12) != bytes.fromhex(record['source_record_hex']):
                raise RomError('A cry descriptor was changed before retirement')
    extra=[(entry['start'],entry['end']) for entry in plan()['reference_data']]
    current_extra=[(a,b) for a,b in extra if rom.read(a,b-a)==rom.source[a:b]]
    targets=[(row['wave_header'],row['logical_end']) for row in rows]
    known={record['pointer_cell']:row['wave_header'] for row in rows for record in row['tone_records']}
    for data,typed in ((rom.source,source_images+extra),(rom.data,list(live_images)+current_extra)):
        spans=_merged(typed);starts=[a for a,b in spans]
        for site,value in _references(data,targets):
            target=(value-GBA_BASE)&0x1FFFFFF
            if known.get(site)==target or _contains(site,spans,starts):
                continue
            raise RomError(f'Cry retirement has an unreviewed live reference at 0x{site:X}')
        # A song voicebank must not address any interior of the cry tables.
        # These are the two proven native cry-dispatch LDR pool cells.
        native_tables={0xA35EC:TONE_TABLES[0],0xA35DC:TONE_TABLES[1]}
        tone_targets=[(table,table+TONE_COUNT*12) for table in TONE_TABLES]
        for site,value in _references(data,tone_targets):
            target=(value-GBA_BASE)&0x1FFFFFF
            if native_tables.get(site)==target or _contains(site,spans,starts):
                continue
            raise RomError(f'Cry table has an unreviewed music/voicebank reference at 0x{site:X}')
    return {'owners':[(row['retire_start'],row['retire_end']) for row in rows]}


def validate(project):
    rom=project.rom
    if not any(any(a <= row['retire_start'] and row['retire_end'] <= b for a,b in rom.recycled_ranges)
               for row in plan()['rows']):
        return []
    if not recognized(rom):
        return [{'severity':'error','message':'Default cry retirement descriptors or owned ranges differ'}]
    return []


def apply(project):
    rom=project.rom
    if recognized(rom):
        return {'cries':len(plan()['rows']),'recovered_bytes':plan()['recovered_bytes'],
                'affected_old_species':plan()['affected_old_species']}
    prepare(project)
    authorize(rom)
    with rom.transaction('Share explicitly listed old native cries and reclaim encoded interiors'):
        for row in plan()['rows']:
            for record in row['tone_records']:
                rom.write(record['record_offset'],bytes.fromhex(plan()['default_donor_tones'][int(record['reverse'])]))
        for row in plan()['rows']:
            rom.recycle(row['retire_start'],row['retire_end'])
        issues=validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'cries':len(plan()['rows']),'recovered_bytes':plan()['recovered_bytes'],
            'affected_old_species':plan()['affected_old_species']}
