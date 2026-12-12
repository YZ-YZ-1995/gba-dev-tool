"""Move only closed, complete graphics owners through proved sprite-tail space."""
from bisect import bisect_right
from collections import defaultdict
import hashlib
import struct

from . import lossless_sprite_tail_batch as tails
from .icon_space_compaction import _references
from .resource_manager import TABLES
from .resources import ResourceError
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes


def _validate(project):
    errors = [row for row in project.validate() if row['severity'] == 'error']
    if errors:
        raise RomError('Small art compaction: ' + errors[0]['message'])


def _assets(project, maximum):
    rom = project.rom
    allocated = dict(rom.allocations)
    result = {}

    def add(start, cell, owner, metadata=b''):
        end = allocated[start]
        row = result.setdefault((start,end), {'start':start, 'end':end, 'cells':{}, 'owners':[]})
        row['cells'][cell] = struct.unpack('<I',rom.read(cell,4))[0]
        row['owners'].append(dict(owner, cell=cell, metadata=metadata))

    for kind, table in TABLES.items():
        for species in range(project.adapter.species_count):
            try:
                asset = project.resources._asset(species,kind)
            except (ResourceError,RomError):
                if species in (0,1199):continue
                raise
            start = asset['offset']; end = allocated.get(start)
            if (end is None or end-start>maximum or not asset['size']<=end-start<asset['size']+4
                    or (kind=='icon' and maximum<=424 and not asset['compressed'])):
                continue
            cell = asset['pointer_offset']
            add(start,cell,{'kind':kind,'species':species,'decoded_sha256':hashlib.sha256(asset['decoded']).hexdigest()},
                rom.read(cell+4,table['stride']-4))
    from .item_icons import approved_references
    from .item_addition import ICON_REFERENCES
    item_table = rom.pointer(ICON_REFERENCES[0])
    for cell,value in approved_references(rom).items():
        start = value-GBA_BASE
        if start in allocated and allocated[start]-start<=maximum:
            add(start,cell,{'kind':'item_icon' if (cell-item_table)%8==0 else 'item_palette',
                            'item':(cell-item_table)//8})
    for row in result.values():
        row['sha256'] = hashlib.sha256(rom.read(row['start'],row['end']-row['start'])).hexdigest()
    return result


def _closed(rom, assets):
    spans = sorted(assets)
    if not spans:return {},0
    starts = [a for a,b in spans]
    actual = defaultdict(dict)
    for site,value in _references(rom.data,spans):
        target = (value-GBA_BASE)&0x1ffffff
        actual[spans[bisect_right(starts,target)-1]][site] = value
    # Four individually rooted and unchanged BDPCM words are the entire exception.
    # No other audio/image, retired-byte or generic scalar waiver is accepted.
    from .small_art_reference_proof import approved_references
    approved=approved_references(rom,spans)
    result = {span:row for span,row in assets.items()
              if {site:value for site,value in actual[span].items() if approved.get(site)!=value}==row['cells']}
    return result,len(assets)-len(result)


def _clear_holes(rom, holes):
    """A new target must have no existing incoming word through any mirror."""
    if not holes:return []
    forbidden = sorted({(value-GBA_BASE)&0x1ffffff for _,value in _references(rom.data,holes)})
    result = []
    for start,end in holes:
        cursor = start
        for target in forbidden[bisect_right(forbidden,start-1):bisect_right(forbidden,end-1)]:
            if cursor<target:result.append((cursor,target))
            cursor = target+1
        if cursor<end:result.append((cursor,end))
    return result


def _components(pools, fixed, movable, minimum):
    result = []
    for pool_start,pool_end in pools:
        cursor = pool_start; run = []
        def finish(end):
            if run and end-((cursor+3)&~3)>=minimum:
                result.append({'start':cursor,'end':end,'assets':run.copy(),
                               'bytes':sum(row['end']-row['start'] for row in run)})
        for start,end in sorted(fixed):
            if end<=pool_start or start>=pool_end:continue
            if (start,end) in movable:
                run.append(movable[start,end])
            else:
                finish(start);cursor=max(cursor,end);run=[]
        finish(pool_end)
    return sorted(result,key=lambda row:(-(row['end']-row['start'])/row['bytes'],-(row['end']-row['start'])))


def _place(groups, holes):
    selected = []
    for group in groups:
        trial = holes.copy(); moves=[]
        for row in sorted(group['assets'],key=lambda row:row['start']-row['end']):
            size = row['end']-row['start']
            choices = [(b-((a+3)&~3)-size,index,(a+3)&~3) for index,(a,b) in enumerate(trial)
                       if ((a+3)&~3)+size<=b
                       and not (a<group['end'] and group['start']<b)]
            if not choices:break
            _,index,target = min(choices)
            a,b = trial[index];trial[index]=(target+size,b)
            moves.append(dict(row,target=target))
        else:
            holes=trial
            selected.append(dict(group,moves=moves))
    return selected


def _move(rom, groups):
    moves = [row for group in groups for row in group['moves']]
    for row in moves:
        start,end,target=row['start'],row['end'],row['target']
        payload=rom.read(start,end-start)
        if ((start,end) not in rom.allocations or hashlib.sha256(payload).hexdigest()!=row['sha256']
                or any(struct.unpack('<I',rom.read(cell,4))[0]!=value for cell,value in row['cells'].items())):
            raise RomError('Small art source owner changed after planning')
        rom.allocate(end-start,at=target)
        rom.write(target,payload)
        for cell,value in row['cells'].items():
            rom.write(cell,struct.pack('<I',(value&0xfe000000)+target))
    for row in moves:
        rom.release(row['start'],row['end'])
    return moves


def _verified(project, moves):
    rom=project.rom
    expected={};spans=[]
    for row in moves:
        target,size=row['target'],row['end']-row['start']
        if ((target,target+size) not in rom.allocations
                or hashlib.sha256(rom.read(target,size)).hexdigest()!=row['sha256']):
            raise RomError('Small art destination payload or allocation differs')
        spans.append((target,target+size))
        for cell,value in row['cells'].items():
            expected[cell]=(value&0xfe000000)+target
        for owner in row['owners']:
            cell=owner['cell'];metadata=owner['metadata']
            if rom.read(cell+4,len(metadata))!=metadata:
                raise RomError('Small art resource metadata changed')
            if 'species' in owner:
                asset=project.resources._asset(owner['species'],owner['kind'])
                if hashlib.sha256(asset['decoded']).hexdigest()!=owner['decoded_sha256']:
                    raise RomError('Small art decoded pixels changed')
    if spans and dict(_references(rom.data,sorted(spans)))!=expected:
        raise RomError('Small art destinations have unreviewed incoming words')


def prepare(project):
    rom=project.rom
    if rom.sha256!=VERIFIED_SHA256 or not tails.recognized(rom):
        raise RomError('Small art compaction requires complete recognized lossless sprite tails')
    ranges=tails.owners(rom)
    maximum=min(424,max(b-a for a,b in ranges))
    assets,rejected=_closed(rom,_assets(project,maximum))
    assets={span:row for span,row in assets.items() if not any(a<=span[0] and span[1]<=b for a,b in ranges)}
    groups=_components(rom.recycled_ranges,rom.allocations,assets,512)
    holes=_clear_holes(rom,_holes(ranges,rom.allocations))
    selected=_place(groups,holes)
    return {'phase1':selected,'rejected_small_owners':rejected,'tail_ranges':ranges}


def apply(project):
    """One undoable copy/remap/release transaction; no new authorization or runtime."""
    _validate(project)
    plan=prepare(project)
    if not plan['phase1']:
        return {'phase1_moves':0,'phase2_moves':0,'large_components':[]}
    rom=project.rom
    with rom.transaction('Compact closed small graphics through proved sprite tails'):
        first=_move(rom,plan['phase1'])
        _verified(project,first)
        freed=[(row['start'],row['end']) for row in first]
        # Only slots opened by this first phase are landing space. Other PCM,
        # source, code and table pools are never selected as destinations.
        holes=[(a,b) for a,b in _holes(rom.recycled_ranges,rom.allocations)
               if any(a<y and x<b for x,y in freed)]
        holes=_clear_holes(rom,holes)
        assets,rejected=_closed(rom,_assets(project,1024))
        assets={span:row for span,row in assets.items()
                if not any(a<=span[0] and span[1]<=b for a,b in plan['tail_ranges'])}
        groups=_components(rom.recycled_ranges,rom.allocations,assets,1359)
        groups.sort(key=lambda row:(-(row['end']-row['start']>=1760),-(row['end']-row['start'])/row['bytes']))
        second_groups=_place(groups,holes)
        second=_move(rom,second_groups)
        _verified(project,first+second)
        if not tails.recognized(rom):raise RomError('Small art compaction changed its sprite-tail origin')
        _validate(project)
    return {'phase1_moves':len(first),'phase1_bytes':sum(row['end']-row['start'] for row in first),
            'phase2_moves':len(second),'phase2_bytes':sum(row['end']-row['start'] for row in second),
            'large_components':[{'start':row['start'],'end':row['end']} for row in second_groups],
            'rejected_small_owners':plan['rejected_small_owners'],'rejected_second_owners':rejected}
