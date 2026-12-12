"""Keep 12 reviewed legacy icon first frames and reclaim their raw owners."""
from bisect import bisect_right
from pathlib import Path
import hashlib
import json
import struct
from weakref import WeakKeyDictionary

from . import compressed_static_icons as icons
from .icon_space_compaction import _references
from .resource_manager import TABLES
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MANIFEST = Path(__file__).with_name('data').joinpath('legacy_static_icon_compaction5.json')
MANIFEST_SHA = '8a6c785f0a4c609ffbfd3d4dc4737d17f582b3d6c2b341995322fef9568eb1e0'
_PLAN = None
_SOURCE = WeakKeyDictionary()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def plan():
    global _PLAN
    if _PLAN is None:
        raw = MANIFEST.read_bytes()
        if _sha(raw) != MANIFEST_SHA:
            raise RomError('Legacy icon compaction manifest differs')
        _PLAN = json.loads(raw)
    return _PLAN


def _source(rom):
    if rom.sha256 != VERIFIED_SHA256 or plan()['source_sha256'] != VERIFIED_SHA256:
        raise RomError('Legacy icon compaction requires the reviewed source ROM')
    if rom in _SOURCE:
        return _SOURCE[rom]
    rows = plan()['rows']
    offsets = [row['offset'] for row in rows]
    from . import legacy_static_icon_compaction as first, legacy_static_icon_compaction2 as second
    from . import legacy_static_icon_compaction3 as third, legacy_static_icon_compaction4 as fourth
    previous = {row['offset'] for owner in (first, second, third, fourth) for row in owner.plan()['rows']}
    if (not rows or len(offsets) != len(set(offsets))
            or previous.intersection(offsets)
            or plan()['source_icon_table'] != TABLES['icon']['offset']
            or plan()['recovered_bytes'] != sum(1024-row['packed_size'] for row in rows)):
        raise RomError('Legacy icon batch 5 manifest geometry differs')
    for entry in plan()['extra_data']:
        if _sha(rom.source[entry['start']:entry['end']]) != entry['sha256']:
            raise RomError('Legacy icon typed-data reference evidence differs')
    packed_frames = {}
    from . import legacy_icon_reference_proof5 as switch_proof
    proved_words = {entry['site']: entry for entry in switch_proof.records(rom.source)}
    for row in rows:
        at = row['offset']
        raw = rom.source[at:at+1024]
        packed = icons.compress_frame(raw[:512])
        all_owners = [i for i in range(1200)
                      if struct.unpack_from('<I', rom.source, TABLES['icon']['offset']+4*i)[0] == GBA_BASE+at]
        if (_sha(raw) != row['source_sha256'] or len(packed) != row['packed_size']
                or _sha(packed) != row['packed_sha256']
                or at & 3 or not all_owners or all_owners != row['species']
                or any(i >= 1199 for i in all_owners)):
            raise RomError('Legacy icon source pixels, table owners or compression differ')
        packed_frames[at] = packed
    for entry in plan().get('exact_words', []):
        a, b, site, value = (entry[key] for key in ('start', 'end', 'site', 'value'))
        proof = proved_words.get(site)
        if (not a <= site or site+4 > b or _sha(rom.source[a:b]) != entry['sha256']
                or struct.unpack_from('<I', rom.source, site)[0] != value
                or proof is None or any(entry.get(key) != val for key,val in proof.items())):
            raise RomError('Legacy icon exact reference proof differs')
    _SOURCE[rom] = packed_frames
    return packed_frames


def authorize(rom):
    _source(rom)
    for row in plan()['rows']:
        at = row['offset']
        if not rom._writable(at,at+1024):
            rom.authorize(at,at+1024,'UE55 reviewed legacy icon compaction')


def _pixel_reference(site, spans, starts):
    index = bisect_right(starts,site)
    return any(a <= site and site+4 <= b for a,b in spans[max(0,index-8):index])


def prepare(project):
    rom, resources = project.rom, project.resources
    _source(rom)
    if icons.runtime(rom) is None:
        raise RomError('Legacy icons require the installed compressed static icon runtime')
    rows = plan()['rows']
    spans = [(row['offset'],row['offset']+1024) for row in rows]
    source_spans = resources._source_intervals()
    for at,end in spans:
        if ((at,end) not in source_spans
                or any(a<end and at<b and (a,b)!=(at,end) for a,b in source_spans)
                or any(row['start'] < end and at < row['end'] for row in plan()['extra_data'])
                or rom.read(at,1024) != rom.source[at:end]
                or any(a<end and at<b for a,b in rom.allocations+rom.recycled_ranges)):
            raise RomError('Legacy icon is edited, overlapping or already reclaimed')
    current_spans = set()
    cells = {}
    row_at = {row['offset']:row for row in rows}
    for kind in TABLES:
        for species in range(resources._species_count()):
            try:
                asset = resources._asset(species,kind)
            except (ValueError,RomError):
                if species not in (0,1199):
                    raise
                continue
            current_spans.add((asset['offset'],asset['offset']+asset['size']))
            if kind == 'icon' and asset['offset'] in row_at:
                if (asset['size'] != 1024
                        or asset['decoded'] != rom.source[asset['offset']:asset['offset']+1024]):
                    raise RomError('Legacy icon current owner differs')
                cells[asset['pointer_offset']] = asset['offset']
    for row in rows:
        for species in row['species']:
            cell = resources._pointer_at(species,'icon')
            if cells.get(cell) != row['offset']:
                raise RomError('Legacy icon original species changed before compaction')
    # Its three native readers use the relocated table; retain the exact dead copy.
    old_cells = {}
    for row in rows:
        for species in row['species']:
            cell = TABLES['icon']['offset']+species*4
            if (rom.read(cell,4) == struct.pack('<I',GBA_BASE+row['offset'])
                    and not any(a<cell+4 and cell<b for a,b in rom.allocations+rom.recycled_ranges)):
                old_cells[cell] = row['offset']
    source_extra = [(entry['start'],entry['end']) for entry in plan()['extra_data']]
    current_extra = [(a,b) for a,b in source_extra if rom.read(a,b-a) == rom.source[a:b]]
    # One relocated pure stats table is native-rooted in this exact current
    # layout. It deliberately differs from source, so require the complete
    # current allocation, root, geometry and fingerprint before using it.
    for entry in plan()['current_extra_data']:
        a,b=entry['start'],entry['end']
        if ((a,b) not in rom.allocations
                or resources.adapter.species_offset('species') != a
                or b-a != resources._species_count()*28
                or _sha(rom.read(a,b-a)) != entry['sha256']):
            raise RomError('Legacy icon current scalar-data owner differs')
        current_extra.append((a,b))
    for data,typed,known in ((rom.source,source_spans+source_extra,
                            {TABLES['icon']['offset']+i*4:row['offset'] for row in rows for i in row['species']}),
                           (rom.data,sorted(current_spans)+current_extra,cells|old_cells)):
        merged = []
        for a,b in sorted(typed):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0],max(b,merged[-1][1]))
            else:
                merged.append((a,b))
        typed = merged
        starts = [a for a,b in typed]
        exact = {entry['site']: entry['value'] for entry in plan().get('exact_words', [])
                 if data[entry['start']:entry['end']] == rom.source[entry['start']:entry['end']]}
        for site,value in _references(data,spans):
            target = (value-GBA_BASE)&0x1FFFFFF
            if (known.get(site) == target or exact.get(site) == value
                    or _pixel_reference(site,typed,starts)):
                continue
            raise RomError(f'Legacy icon has an unreviewed live reference at 0x{site:X}')
    return cells


def placement(rom):
    """Fill existing small holes first, preserving newly retired contiguous owners."""
    from .table_compaction import _holes
    existing = [(a,b) for a,b,_ in rom.free_ranges] + rom.recycled_ranges
    holes = [(a,b,False,0) for a,b in _holes(existing,rom.allocations)]
    # When existing holes are exhausted, sacrifice isolated owners before
    # adjacent components that can host a complete front/back battle sprite.
    components = []
    for row in sorted(plan()['rows'], key=lambda row: row['offset']):
        a, b = row['offset'], row['offset']+1024
        if components and a == components[-1][1]:
            components[-1] = (components[-1][0], b)
        else:
            components.append((a,b))
    for row in plan()['rows']:
        at = row['offset']
        length = next(b-a for a,b in components if a <= at < b)
        holes.append((at,at+1024,True,length))
    result = {}
    for row in sorted(plan()['rows'],key=lambda row:(-row['packed_size'],row['offset'])):
        size = row['packed_size']
        choices = [(new,component,b-((a+3)&~3)-size,(a+3)&~3,i)
                   for i,(a,b,new,component) in enumerate(holes) if ((a+3)&~3)+size<=b]
        if not choices:
            raise RomError('Legacy icon batch 5 has no approved placement for its compressed frames')
        _,_,_,at,index = min(choices)
        a,b,new,component = holes.pop(index)
        result[row['offset']] = at
        if a<at:holes.append((a,at,new,component))
        if at+size<b:holes.append((at+size,b,new,component))
    return result


def approved_references(rom):
    try:
        packed_frames = _source(rom)
        if icons.runtime(rom) is None:
            return {}
        table = rom.pointer(0x138)
        table_owner = next(((a,b) for a,b in rom.allocations if a == table), None)
        if (table != rom.pointer(0xD3048) or table_owner is None
                or (table_owner[1]-table) % 4 or table_owner[1]-table < 1200*4):
            return {}
        result = {}
        for row in plan()['rows']:
            at = row['offset']
            pointer = struct.unpack_from('<I',rom.data,table+row['species'][0]*4)[0]
            if not icons.MIRROR_BASE <= pointer < icons.MIRROR_BASE+len(rom.source):
                return {}
            destination = pointer-icons.MIRROR_BASE
            packed = packed_frames[at]
            if ((destination,destination+len(packed)) not in rom.allocations
                    or rom.read(destination,len(packed)) != packed
                    or not any(a <= at and at+1024 <= b for a,b in rom.recycled_ranges)):
                return {}
            for species in row['species']:
                cell = table+species*4
                pointer = icons.MIRROR_BASE+destination
                if rom.read(cell,4) != struct.pack('<I',pointer):
                    return {}
                result[cell] = pointer
        # A retired raw owner can contain later complete registered allocations.
        # Every remaining byte must still be the explicit FF written by recycle.
        ordered = sorted(rom.allocations)
        for row in plan()['rows']:
            cursor, end = row['offset'], row['offset']+1024
            for a,b in ordered:
                if b <= cursor:
                    continue
                if a >= end:
                    break
                if cursor < a and rom.read(cursor, a-cursor) != b'\xFF'*(a-cursor):
                    return {}
                cursor = min(end, max(cursor, b))
                if cursor == end:
                    break
            if cursor < end and rom.read(cursor, end-cursor) != b'\xFF'*(end-cursor):
                return {}
        return result
    except (ValueError,RomError,struct.error):
        return {}


def validate(project):
    rom = project.rom
    if not any(any(a < row['offset']+1024 and row['offset'] < b for a,b in rom.recycled_ranges)
               for row in plan()['rows']):
        return []
    try:
        _source(rom)
        if not approved_references(rom):
            raise RomError('owned first-frame streams, icon pointers or retired ranges differ')
        for row in plan()['rows']:
            for species in row['species']:
                asset = project.resources._asset(species,'icon')
                if asset['decoded'] != rom.source[row['offset']:row['offset']+512]:
                    raise RomError('legacy icon first-frame pixels changed')
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Legacy static icon compaction batch 5: '+str(error)}]


def apply(project):
    if approved_references(project.rom):
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
        return {'icons':len(plan()['rows']),'recovered_bytes':plan()['recovered_bytes']}
    cells = prepare(project)
    rom = project.rom
    placements = placement(rom)
    authorize(rom)
    with rom.transaction('Keep reviewed legacy icon first frames and reclaim second frames'):
        for row in plan()['rows']:
            at = row['offset']
            rom.recycle(at,at+1024)
        destinations = {}
        for row in plan()['rows']:
            at = row['offset']
            destination = placements[at]
            packed = _source(rom)[at]
            rom.allocate(len(packed),4,at=destination)
            rom.write(destination,packed)
            destinations[at] = destination
        for cell,at in cells.items():
            rom.write(cell,struct.pack('<I',icons.MIRROR_BASE+destinations[at]))
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'icons':len(plan()['rows']),'species':[i for row in plan()['rows'] for i in row['species']],
            'recovered_bytes':plan()['recovered_bytes'],'animation':'first frame only'}
