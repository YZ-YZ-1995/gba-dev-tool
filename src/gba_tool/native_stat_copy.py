"""Opportunist and Mirror Herb share exact successful stat-rise groups."""
import hashlib
from pathlib import Path
import struct

from . import native_stat_copy_storage as storage
from .ability_summary_text import matches_text
from .adapters import decode_text,encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_owned
from .wind_abilities import _assemble,_call,_jump

ABILITY,ITEM,EFFECT=365,836,253
WRITER,SWITCH=0x1D6C87C,0x4C924
COMMANDS=(0x49,0x3D,0x3E,0x3F,0x3C)
COMMAND_FIELDS=tuple(0x1D77120+x*4 for x in COMMANDS)
BELLY=0x1D6643C
HOOKS=(WRITER,SWITCH,*COMMAND_FIELDS,BELLY)
BEFORE=(bytes.fromhex('30223b70254b1968'),bytes.fromhex('5825011c69438919'),
        *(struct.pack('<I',x)for x in (0x09D586A9,0x0804B665,0x0804B6A5,0x0804B6BD,0x0804B659)),
        bytes.fromhex('70b50c25194b1b88'))
DESCRIPTIONS={ABILITY:'对手成功提高能力时，跟随提高相同的能力等级。',
              ITEM:'对手成功提高能力时，仅一次复制该次整组能力提升。'}
HELPERS=(('record',328,'ca0a2639a6edc7adbfa5ddc0d3edb32a16919c8fc885e78ba1bc6b61e4bbc24d'),
         ('dispatch',350,'40ec8402a2a8686a20fbaae5062e6d637d5bddce3c8b88efbfab1aca3762dcd7'),
         ('apply',276,'81ab68854e95c77a2723d3b6c29da63eeb52030c4d0889c5642e9a4faa5157b1'))
# Native stat animation/message and native held-item animation/removal. The
# owner-specific return instructions restore the original script globals.
STAT_MESSAGE=bytes.fromhex('391000135e3dd70983c500124000')


def helpers():
    for name,size,digest in HELPERS:
        data=(Path(__file__).with_name('data')/('stat_copy_'+name+'.bin')).read_bytes()
        if len(data)!=size or hashlib.sha256(data).hexdigest()!=digest:
            raise RomError('Stat-copy fixed ABI '+name+' helper differs')
        yield data


def scripts():
    return STAT_MESSAGE+b'\x3c',bytes.fromhex('450a0700000000')+STAT_MESSAGE+bytes.fromhex('6a0a3c')


def writer(core):
    return _assemble([
        ('h',0xB41F,0x783A,0x1A9B,0x0029),('ldr',2,0x0202448E),
        ('h',0x7812,0x2007,0x4002,0x2000),('ldr',4,core|1),('bl','call'),
        ('h',0xBC1F,0x2230,0x703B),
        ('ldr',3,0x02024218),('h',0x6819),*_jump(0x09D6C884),
        ('label','call'),('h',0x4720),
    ])


def switch(core):
    return _assemble([
        ('h',0xB40F,0x0001,0x2003),*_call(core),('h',0xBC0F,0x2558,0x1C01,0x4369,0x1989),
        *_jump(0x0804C92C),('label','call'),('h',0x4718),
    ])


def gate(dispatch,apply,ability_script,item_script,old):
    return _assemble([
        ('h',0xB51F,0x2001),('ldr',1,ability_script),('ldr',2,item_script),
        ('ldr',3,apply|1),('ldr',4,dispatch|1),('bl','call'),
        ('h',0x2800),('b',0,'old'),('h',0xBD1F),('label','old'),
        ('h',0xBC1F,0xBC08,0x469E),('ldr',3,old),('h',0x4718),
        ('label','call'),('h',0x4720),
    ])


def restore(core,ability_script,item_script):
    sa,si=scripts()
    return _assemble([
        ('h',0xB50F),('ldr',0,0x02024214),('h',0x6800),
        ('ldr',1,ability_script+len(sa)-1),('h',0x4288),('b',0,'yes'),
        ('ldr',1,item_script+len(si)-1),('h',0x4288),('b',1,'old'),
        ('label','yes'),('h',0x2002),*_call(core),('label','old'),
        ('h',0xBC0F,0xBC08,0x469E),('ldr',3,0x0804B659),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def belly_native():
    return _assemble([
        ('h',0xB570,0x250C),('ldr',3,0x020241EA),('h',0x881B),
        ('ldr',0,0x09D66445),('h',0x4700),
    ])


def belly(core,stats,original):
    # Belly Drum writes the chosen stat directly. Capture its actual successful
    # delta around that one exact original helper; failed uses produce none.
    return _assemble([
        ('h',0xB5F0),('ldr',0,0x0202420B),('h',0x7804),
        ('ldr',0,0x020241EA),('h',0x8800,0x210C,0x4348),('ldr',1,stats),
        ('h',0x1840,0x7A47,0x2258,0x4362),('ldr',1,0x0202409C),
        ('h',0x1855,0x19ED,0x782E),*_call(original),('h',0xB401,0x782B,0x1B9B),
        ('h',0x2B00),('b',13,'done'),('h',0x2000,0x0021,0x003A),('ldr',5,core|1),('bl','record'),
        ('label','done'),('h',0xBC01,0xBDF0),('label','call'),('h',0x4718),
        ('label','record'),('h',0x4728),
    ])


def programs(record,dispatch,apply,ability_script,item_script,stats,original):
    olds=tuple(struct.unpack('<I',x)[0]for x in BEFORE[2:6])
    return (writer(record),switch(dispatch),*(gate(dispatch,apply,ability_script,item_script,old)for old in olds),
            restore(dispatch,ability_script,item_script),belly(record,stats,original))


def hook(at,register=0):
    return struct.pack('<HHI',0x4800|register<<8,0x4700|register<<3,GBA_BASE+at+1)


class _NativeView:
    def __init__(self,rom):self._rom=rom
    def __getattr__(self,name):return getattr(self._rom,name)
    def read(self,at,size):
        data=bytearray(self._rom.read(at,size))
        for field,before in zip(HOOKS,BEFORE):
            lo,hi=max(at,field),min(at+size,field+len(before))
            if lo<hi:data[lo-at:hi-at]=before[lo-field:hi-field]
        return bytes(data)


def _dependencies(rom):
    if rom.sha256!=VERIFIED_SHA256 or not storage.approved_storage(rom):
        raise RomError('Stat-copy requires complete owned 0x148 battle storage')
    from . import native_syrup_bomb
    native_syrup_bomb._stat_dependency(_NativeView(rom))
    for start,end in ((0x1D686A4,0x1D688A0),(0x1D6643C,0x1D664B0),
                      (0x4B658,0x4B690),(0x4B6A4,0x4B6F4),(0x2DB7B4,0x2DB7C8)):
        current=bytearray(rom.read(start,end-start))
        # The original Belly Drum helper's sole move-row literal follows the
        # already expanded move table through its original reviewed field.
        if start==0x1D6643C:
            at=0x1D664AC
            if rom.pointer(at)!=rom.pointer(0x1CC):
                raise RomError('Stat-copy Belly Drum move-table dependency differs')
            current[:len(BEFORE[-1])]=BEFORE[-1]
            current[at-start:at-start+4]=rom.source[at:at+4]
        if bytes(current)!=rom.source[start:end]:
            raise RomError('Stat-copy native item/script dependency differs at '+hex(start))


def authorize(rom):
    if rom.sha256!=VERIFIED_SHA256 or tuple(rom.source[a:a+len(b)]for a,b in zip(HOOKS,BEFORE))!=BEFORE:
        raise RomError('Stat-copy requires verified native writer, groups and copy lifecycle')
    for at,before in zip(HOOKS,BEFORE):
        if not rom._writable(at,at+len(before)):
            rom.authorize(at,at+len(before),'UE55 exact successful stat-copy groups')


def _owned(rom):
    core=rom.pointer(WRITER+4)-1
    owners=[]
    for code in (*helpers(),*scripts(),belly_native()):
        found=[a for a,b in rom.allocations if b-a==len(code) and rom.read(a,len(code))==code]
        if len(found)!=1:raise RomError('Stat-copy requires unique complete helper and script owners')
        owners.append(found[0])
    stats=GBA_BASE+rom.pointer(0x1CC)
    codes=programs(*(GBA_BASE+x for x in owners[:5]),stats,GBA_BASE+owners[-1])
    entries=[core,rom.pointer(SWITCH+4)-1]+[rom.pointer(x)-1 for x in COMMAND_FIELDS]+[rom.pointer(BELLY+4)-1]
    for i,(at,code)in enumerate(zip(entries,codes)):
        expected=expected_hook(i,at)
        if ((at,at+len(code))not in rom.allocations or rom.read(at,len(code))!=code
                or rom.read(HOOKS[i],len(expected))!=expected):
            raise RomError('Stat-copy complete owned wrapper or original field differs')
    from .item_addition import item_layout
    table,count=item_layout(rom);row=table+ITEM*44
    names=rom.pointer(0x1C0)
    if (count<=ITEM-800 or decode_text(rom.read(row,14))!='模仿香草'
            or decode_text(rom.read(names+ABILITY*13,13))!='跟风'
            or rom.read(row+18,2)!=bytes((EFFECT,0))
            or any(i!=ITEM and rom.read(table+i*44+18,1)==bytes((EFFECT,))
                   for i in range(800+count))):
        raise RomError('Stat-copy ability or item effect metadata differs')
    cells=(rom.pointer(0x1C4)+ABILITY*4,row+20)
    for (ident,text),cell in zip(DESCRIPTIONS.items(),cells):
        at=rom.pointer(cell);expected=encode_text(text)
        if ident == ABILITY:
            matches = (at, at + len(expected)) in rom.allocations and matches_text(rom, at, expected)
        else:
            matches = matches_owned(rom, ident, at, expected)
        if not matches:
            raise RomError('Stat-copy owned description differs')
    _dependencies(rom)
    return owners,entries


def expected_hook(index,at):
    if index in (0,1,len(HOOKS)-1):
        return hook(at,2 if index==1 else 0)
    return struct.pack('<I',GBA_BASE+at+1)


def native_dependency_hooks(rom):
    if tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
    _owned(rom)
    return list(zip(HOOKS,BEFORE))


def recognized(rom,ident):
    if ident not in (ABILITY,ITEM):return False
    try:_owned(rom);return True
    except (RomError,ValueError,struct.error):return False


def validate(project):
    try:
        rom=project.rom
        if tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
        _owned(rom)
        return []
    except (RomError,ValueError,struct.error,OSError)as error:
        return [{'severity':'error','message':'Stat-copy: '+str(error)}]


def install(project):
    rom=project.rom;authorize(rom);_dependencies(rom)
    row=project.item_addition.offset+ITEM*44
    if (tuple(rom.read(a,len(b))for a,b in zip(HOOKS,BEFORE))!=BEFORE
            or decode_text(rom.read(row,14))!='模仿香草' or rom.read(row+18,2)!=b'\0\0'
            or project.adapter.get_record('abilities',ABILITY)['name']!='跟风'):
        raise RomError('Stat-copy requires its untouched inert ability and herb')
    if any(rom.read(project.item_addition.offset+i*44+18,1)==bytes((EFFECT,))
           for i in range(800+project.item_addition.new_id_count)):
        raise RomError('Stat-copy reserved herb effect is already used')
    with rom.transaction('Reuse exact successful stat groups for Opportunist and Mirror Herb'):
        owners=[]
        payloads=(*helpers(),*scripts(),belly_native())
        for code in payloads:
            at=_allocate_best(rom,len(code),0,len(rom.data));rom.write(at,code);owners.append(at)
        codes=programs(*(GBA_BASE+x for x in owners[:5]),GBA_BASE+rom.pointer(0x1CC),GBA_BASE+owners[-1])
        entries=[]
        for i,code in enumerate(codes):
            at=_allocate_best(rom,len(code),0,len(rom.data));rom.write(at,code);entries.append(at)
            rom.write(HOOKS[i],expected_hook(i,at))
        cells=(project.ability_addition.layout['descriptions']+ABILITY*4,row+20)
        texts=[]
        for cell,text in zip(cells,DESCRIPTIONS.values()):
            data=encode_text(text);at=_allocate_best(rom,len(data),0,len(rom.data));rom.write(at,data)
            rom.write_pointer(cell,at);texts.append(at)
        rom.write(row+18,bytes((EFFECT,)))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'ability':ABILITY,'item':ITEM,'helpers':owners[:3],'entries':entries,'scripts':owners[3:5],'texts':texts,
            'bytes':sum(map(len,payloads))+sum(map(len,codes))+sum(len(encode_text(x))for x in DESCRIPTIONS.values()),
            'storage_size':storage.SIZE,'mode_offset':0x131,'queue_offset':0x134,'context_offset':0x144}
