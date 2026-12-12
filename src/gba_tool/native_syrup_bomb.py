"""Syrup Bomb shares native secondary gates, stat changes and end-turn flow."""
import hashlib
from pathlib import Path
import struct

from . import gen9, native_syrup_bomb_storage as storage
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE, TEMPLATE = 990, 52
HOOKS = (0x1D5A460,0x1D4D25C,0x1D53560,0x4C934,0x1D7718C,0x1D469C4)
BEFORE = tuple(bytes.fromhex(x) for x in (
    '8b4313800122002d','039b1b78262b05d9','43438049e3180870',
    '2078684383190022','7d9e0408','0844d709'))
REGISTERS = (0,1,1,2,None,None)
NUMERIC = bytes.fromhex('003c0c5a0a00000032000109')
ROW = bytes.fromhex('123c0c5a0a64000032800109')
DESCRIPTION = '使对手沾上糖浆，三回合内每回合结束时速度降低。'
BULLET = (491,396,140,653,331,121,486,412,411,350,360,301,443,296,426,
          190,439,545,402,188,311,192,639,763,247)
BULLET_SOURCE = 0x1D74408
HELPERS = (
    ('mark',68,'ed6fe3ceaee0a8620f875a4ceeae7ab57cdc513c102765f91fcdce9dcf799d4b'),
    ('clear',104,'91bf2ae8fdb9d6eae620d4095a90a406cc6910c2c6230f2e570c64b5e3e77c74'),
    ('tick',192,'9f3c284fd10f0f68beb3a4cbaf930f2f0750040686c959613840d555c7a4c117'),
)
DEPENDENCIES = (
    (0x1D5A380,0x1D5A414,'f1fbca78a12a9d59282d47db5be7bebb8165a65cbee06af42bebeee0faa51159'),
    (0x1D5A45A,0x1D5A46E,'19d5d46203d48e947f73fa963067e9d146fca39d343df43ba628c2c2c7e01286'),
    (0x1D4D25C,0x1D4D288,'d05f24267168f205fd131ad21b9b593a1daeb9c9b4dd20fda01d609ee74a18db'),
    (0x1D5355C,0x1D53574,'7c452da5546aef54e0a4f8d71daaf53cf411624f1032c8b423e345702f3f3128'),
    (0x4C934,0x4C954,'a7860b4f4b8406fa79996f0a8474765687e810c169f0b3c437f891cdcac24056'),
    (0x49E7C,0x49E9A,'9f600cc4161e6e503605f4732dc13e473d5c0cb1d57ecd9f181eb01ec78aa48b'),
)


def helper(index):
    name,size,digest=HELPERS[index]
    data=(Path(__file__).with_name('data')/('syrup_bomb_'+name+'.bin')).read_bytes()
    if len(data)!=size or hashlib.sha256(data).hexdigest()!=digest:
        raise RomError('Syrup Bomb fixed-ABI helper differs')
    return data


def secondary(mark):
    return _assemble([
        ('h',0x438B,0x8013,0xB40F),('ldr',0,0x020241EA),('h',0x8800),
        ('ldr',1,MOVE),('h',0x4288),('b',1,'old'),('h',0x2D00),('b',1,'blocked'),
        ('h',0x0020),('ldr',1,0x0202420B),('h',0x7809),*_call(mark),
        ('label','blocked'),('h',0xBC0F),*_jump(0x09D5A616),
        ('label','old'),('h',0xBC0F,0x2201,0x2D00),*_jump(0x09D5A468),
        ('label','call'),('h',0x4718),
    ])


def end_turn(tick, *, legacy=False):
    return _assemble([
        ('h',0xB40F),('ldr',0,0x0202449C),('h',0x6800,0x7800,0x281E),
        ('b',1,'old'),('h',0x0020),*_call(tick),('h',0x2800),('b',0,'old'),
        ('h',0xBC0F,0x2001),('b',14,'advance'),('label','old'),('h',0xBC0F),
        # Native phase 38 expires Dynamax; it is part of the inclusive range.
        ('label','advance'),('h',0x9B03,0x781B,0x2B26),('b',3 if legacy else 9,'more'),
        *_jump(0x09D4D264),('label','more'),*_jump(0x09D4D270),
        ('label','call'),('h',0x4718),
    ])


def leave(clear):
    return _assemble([
        ('h',0xB40F),*_call(clear),('h',0xBC0F,0x4343),
        ('ldr',1,0x02024064),('h',0x18E3,0x7008),*_jump(0x09D53568),
        ('label','call'),('h',0x4718),
    ])


def switch(clear):
    return _assemble([
        ('h',0xB40F,0x7820),*_call(clear),('h',0xBC0F,0x7820,0x4368,0x1983,0x2200),
        *_jump(0x0804C93C),('label','call'),('h',0x4718),
    ])


def faint(clear):
    return _assemble([
        ('h',0xB507),('ldr',0,0x02024068),('h',0x6800,0x2800),('b',1,'old'),
        ('ldr',0,0x02024214),('h',0x6800,0x7840),*_call(0x0803F3CC),*_call(clear),
        ('label','old'),('h',0xBC07,0xBC08,0x469E),('ldr',3,0x08049E7D),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def programs(mark,clear,tick):
    return (secondary(mark),end_turn(tick),leave(clear),switch(clear),faint(clear))


def _tera_clear(original, marker):
    # The same native helper is reached on leaving, replacement and fainting.
    return _assemble([
        ('h', 0xB507, 0x2100), *_call(marker), ('h', 0xBC07, 0xBC08, 0x469E),
        ('ldr', 3, original | 1), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ]) + struct.pack('<I', marker)


def _clear_link(rom, original, switch_at):
    stock = switch(GBA_BASE + original)
    field, = (at for at in range(0, len(stock), 4)
              if struct.unpack_from('<I', stock, at)[0] == GBA_BASE + original + 1)
    current = rom.pointer(switch_at + field) - 1
    if current == original:
        return current, 0, b''
    size = len(_tera_clear(0, 0))
    marker, = struct.unpack('<I', rom.read(current + size - 4, 4))
    code = _tera_clear(GBA_BASE + original, marker)
    if current < 0 or current & 3 or (current, current + size) not in rom.allocations or rom.read(current, size) != code:
        raise RomError('Syrup Bomb shared form clear runtime differs')
    from .native_tera_shift import verify_form_state
    verify_form_state(rom, marker)
    return current, marker, code


def hook(target,register):
    return struct.pack('<HHI',0x4800|register<<8,0x4700|register<<3,GBA_BASE+target+1)


def _stat_dependency(rom):
    from . import guard_dog,clear_amulet,native_ally_abilities as ally
    start,end=0x1D6C63C,0x1D6C940
    data=bytearray(rom.read(start,end-start))
    for index,at in enumerate(guard_dog.HOOKS):
        target=rom.pointer(at+4)-1
        code=guard_dog.entry(index)
        if (rom.read(at,8)!=guard_dog.hook(target) or (target,target+len(code))not in rom.allocations
                or rom.read(target,len(code))!=code):
            raise RomError('Syrup Bomb complete Guard Dog dependency differs')
    data[guard_dog.HOOKS[0]-start:guard_dog.HOOKS[0]-start+8]=guard_dog.BEFORE[0]
    if not clear_amulet.recognized(rom,clear_amulet.ITEM):
        raise RomError('Syrup Bomb complete Clear Amulet dependency differs')
    data[clear_amulet.HOOK-start:clear_amulet.HOOK-start+8]=clear_amulet.BEFORE
    target=rom.pointer(ally.HOOKS[0]+4)-1
    code,offsets=ally._parts(GBA_BASE+target)
    if ((target,target+len(code))not in rom.allocations or rom.read(target,len(code))!=code
            or any(rom.read(a,8)!=ally.hook(i,target+o)for i,(a,o)in enumerate(zip(ally.HOOKS,offsets)))):
        raise RomError('Syrup Bomb complete ally-ability dependency differs')
    data[ally.HOOKS[3]-start:ally.HOOKS[3]-start+8]=ally.BEFORE[3]
    from . import native_stat_copy as stat_copy
    at, before = stat_copy.WRITER, stat_copy.BEFORE[0]
    if rom.read(at, len(before)) != before:
        if dict(stat_copy.native_dependency_hooks(rom)).get(at) != before:
            raise RomError('Syrup Bomb requires the complete stat-copy writer')
        data[at-start:at-start+len(before)] = before
    digest='3d521ef82e2b2076be5861df2f123d7992cac322cf3eb8a0286fbc98419cece7'
    if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest or hashlib.sha256(data).hexdigest()!=digest:
        raise RomError('Syrup Bomb native stat-stage control flow differs')


def _dependencies(rom):
    if rom.sha256!=VERIFIED_SHA256 or not storage.approved_storage(rom):
        raise RomError('Syrup Bomb requires the complete owned 0x134 battle storage')
    for start,end,digest in DEPENDENCIES:
        data=bytearray(rom.read(start,end-start))
        for at,before in zip(HOOKS,BEFORE):
            if start<=at and at+len(before)<=end:data[at-start:at-start+len(before)]=before
        if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest or hashlib.sha256(data).hexdigest()!=digest:
            raise RomError('Syrup Bomb native dependency differs at '+hex(start))
    from . import native_voice_noise
    native_voice_noise._runtime(rom)  # exact setup/Substitute and protected-secondary consumers
    _stat_dependency(rom)
    if rom.read(BULLET_SOURCE,52)!=struct.pack('<26H',*BULLET,65535):
        raise RomError('Syrup Bomb original ballistic move list differs')
    if (rom.read(0x1D0604B,15)!=bytes.fromhex('391000135e3dd70983c5001240003c')
            or rom.read(0x1D53764,4)!=bytes.fromhex('64400202')):
        raise RomError('Syrup Bomb native stat presentation or switch root differs')


def authorize(rom):
    if rom.sha256!=VERIFIED_SHA256 or tuple(rom.source[a:a+len(b)]for a,b in zip(HOOKS,BEFORE))!=BEFORE:
        raise RomError('Syrup Bomb requires verified native effect and end-turn paths')
    for at,before in zip(HOOKS,BEFORE):
        if not rom._writable(at,at+len(before)):
            rom.authorize(at,at+len(before),'UE55 Syrup Bomb native state paths')


def _owned(rom):
    if (rom.read(rom.pointer(0x1CC)+MOVE*12,12)!=ROW
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Syrup Bomb numeric move or original animation differs')
    helpers=[]
    entries=[rom.pointer(at+4)-1 for at in HOOKS[:4]]+[rom.pointer(HOOKS[4])-1]
    # Resolve each helper from its exact literal slot by comparing all owned
    # helper allocations, then require every full wrapper, never a byte search.
    for i in range(3):
        expected=helper(i)
        matches=[a for a,b in rom.allocations if b-a==len(expected) and rom.read(a,len(expected))==expected]
        if len(matches)!=1:raise RomError('Syrup Bomb requires one complete owned helper')
        helpers.append(matches[0])
    clear_at, _, _ = _clear_link(rom, helpers[1], entries[3])
    codes=programs(GBA_BASE+helpers[0], GBA_BASE+clear_at, GBA_BASE+helpers[2])
    for i,(at,code)in enumerate(zip(entries,codes)):
        expected=struct.pack('<I',GBA_BASE+at+1) if i==4 else hook(at,REGISTERS[i])
        accepted=(code,end_turn(GBA_BASE+helpers[2],legacy=True)) if i==1 else (code,)
        if ((at,at+len(code))not in rom.allocations or rom.read(at,len(code))not in accepted
                or rom.read(HOOKS[i],len(expected))!=expected):
            raise RomError('Syrup Bomb complete owned native wrapper differs')
    bullet=rom.pointer(HOOKS[5]);table=struct.pack('<27H',*BULLET,MOVE,65535)
    if (bullet,bullet+len(table))not in rom.allocations or rom.read(bullet,len(table))!=table:
        raise RomError('Syrup Bomb owned ballistic move list differs')
    desc=rom.pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4);text=encode_text(DESCRIPTION)
    if (desc,desc+len(text))not in rom.allocations or rom.read(desc,len(text))!=text:
        raise RomError('Syrup Bomb owned description differs')
    _dependencies(rom)
    from .native_move_traits import NativeMoveTraits,TABLES
    # Use the existing typed list reader without constructing/authorizing a new
    # manager. Its source prefix, complete owner, termination and sole reference
    # requirements remain intact.
    table,_,count=TABLES['sheer_force']
    manager=object.__new__(NativeMoveTraits)
    manager.rom=rom
    manager.original={'sheer_force':struct.unpack_from('<'+str(count)+'H',rom.source,table)}
    if MOVE not in manager._read('sheer_force')['members']:
        raise RomError('Syrup Bomb native Sheer Force membership differs')
    return helpers,entries


def native_dependency_hooks(rom):
    if tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
    _owned(rom)
    return list(zip(HOOKS,BEFORE))


def approved_references(rom):
    if tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))==BEFORE:return {}
    helpers,entries=_owned(rom)
    references={HOOKS[i]+4:struct.unpack_from('<I',rom.read(HOOKS[i],8),4)[0] for i in range(4)}
    references[HOOKS[4]]=GBA_BASE+entries[4]+1
    references[HOOKS[5]]=GBA_BASE+rom.pointer(HOOKS[5])
    cell=rom.pointer(0x1C3EFC)+(MOVE-1)*4
    references[cell]=GBA_BASE+rom.pointer(cell)
    clear_at, _, clear_code = _clear_link(rom, helpers[1], entries[3])
    wrappers=list(programs(GBA_BASE+helpers[0], GBA_BASE+clear_at, GBA_BASE+helpers[2]))
    wrappers[1]=rom.read(entries[1],len(wrappers[1]))
    codes=[helper(i)for i in range(3)]+wrappers
    for at,data in zip(helpers+entries+[clear_at],codes+[clear_code]):
        for delta in range(len(data)-3):
            word=struct.unpack_from('<I',data,delta)[0]
            if GBA_BASE<=word<0x0E000000 and (word&0x1FFFFFF)<len(rom.data):references[at+delta]=word
    return references


def tera_clear_marker(rom):
    helpers, entries = _owned(rom)
    return _clear_link(rom, helpers[1], entries[3])[1]


def repair_dynamax_duration(project):
    """Restore the native final turn phase without replacing the Syrup Bomb hook."""
    rom = project.rom
    helpers, entries = _owned(rom)
    at = entries[1]
    old = end_turn(GBA_BASE+helpers[2], legacy=True)
    fixed = end_turn(GBA_BASE+helpers[2])
    if rom.read(at, len(old)) != old:
        raise RomError('Dynamax duration repair requires the previous end-turn wrapper')
    offset, = (i for i, (before, after) in enumerate(zip(old, fixed, strict=True)) if before != after)
    with rom.transaction('Restore Dynamax expiry at the native final turn phase'):
        rom.write(at+offset, fixed[offset:offset+1])
        _owned(rom)
    return {'site': at+offset, 'bytes_written': 1, 'allocated_bytes': 0}


def track_tera_lifecycle(rom, marker):
    helpers, entries = _owned(rom)
    if _clear_link(rom, helpers[1], entries[3])[1]:
        raise RomError('Tera Shift lifecycle clear is already installed')
    code = _tera_clear(GBA_BASE + helpers[1], marker)
    at = _allocate_best(rom, len(code), 0, len(rom.data))
    rom.write(at, code)
    for entry, wrapper in zip(entries[2:], (leave, switch, faint), strict=True):
        rom.write(entry, wrapper(GBA_BASE + at))
    return {'clear': at, 'bytes': len(code)}


def recognize(rom,ident,row,animation):
    if ident!=MOVE or row!=ROW or animation!=rom.source[ANIMATIONS+4:ANIMATIONS+8]:return False
    try:
        _owned(rom)
        return True
    except (RomError,ValueError,struct.error):return False


def validate(project):
    try:
        rom,manager=project.rom,project.move_addition
        if tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
        if (not recognize(rom,MOVE,rom.read(manager.offset('stats')+MOVE*12,12),rom.read(ANIMATIONS+MOVE*4,4))
                or MOVE not in project.native_move_traits.layout['sheer_force']['members']):
            raise RomError('Syrup Bomb native mechanism or move metadata differs')
        return []
    except (RomError,ValueError,struct.error)as error:
        return [{'severity':'error','message':'Syrup Bomb: '+str(error)}]


def install(project):
    rom,manager=project.rom,project.move_addition
    authorize(rom);_dependencies(rom)
    pack=next(x for x in gen9.load_pack()['moves']if x['key']=='syrup_bomb')
    desc=manager.offset('descriptions')+(MOVE-1)*4
    if (pack['fields']!={'power':60,'accuracy':90,'pp':10,'priority':0}
            or project.adapter.get_record('moves',MOVE)['name']!='糖浆炸弹'
            or rom.read(manager.offset('stats')+MOVE*12,12)!=NUMERIC
            or tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))!=BEFORE
            or rom.pointer(desc)!=struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE):
        raise RomError('Syrup Bomb requires its untouched Champions numeric move')
    with rom.transaction('Reuse native secondary gates and timed stat changes for Syrup Bomb'):
        project.native_move_traits.extend({'sheer_force':[MOVE]})
        helper_at=[]
        for i in range(3):
            data=helper(i);at=_allocate_best(rom,len(data),0,len(rom.data));rom.write(at,data);helper_at.append(at)
        codes=programs(*(GBA_BASE+x for x in helper_at));entries=[]
        for i,code in enumerate(codes):
            at=_allocate_best(rom,len(code),0,len(rom.data));rom.write(at,code);entries.append(at)
            rom.write(HOOKS[i],struct.pack('<I',GBA_BASE+at+1)if i==4 else hook(at,REGISTERS[i]))
        data=struct.pack('<27H',*BULLET,MOVE,65535);at=_allocate_best(rom,len(data),0,len(rom.data));rom.write(at,data)
        rom.write_pointer(HOOKS[5],at)
        text=encode_text(DESCRIPTION);text_at=_allocate_best(rom,len(text),0,len(rom.data));rom.write(text_at,text)
        rom.write_pointer(desc,text_at);rom.write(manager.offset('stats')+MOVE*12,ROW)
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'move':MOVE,'helpers':helper_at,'entries':entries,'ballistic_table':at,'description':text_at,
            'bytes':sum(len(x)for x in codes)+sum(x[1]for x in HELPERS)+len(data)+len(text),
            'storage_size':storage.SIZE,'timer_mask':0xFF0,'source_offset':storage.SOURCES,
            'limitations':['borrowed basic attack animation','blocked end-turn stat feedback is silent',
                            'natural full battle and hardware not tested']}
