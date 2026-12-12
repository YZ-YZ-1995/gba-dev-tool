"""Cache Supreme Overlord's trainer faint count at the native entry event.

The existing Last Respects mapper/event counters and native Q12 damage chain
are reused. Four cached nibbles occupy the Cud Chew allocation's 14A..14B
padding. Byte 148 and byte 149 retain their existing contents.
"""
import hashlib
from pathlib import Path
import struct

from . import battle_party_tail as tail, native_cud_chew as cud, native_last_respects as last
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

ABILITY, SPECIES, CACHE = 367, 1277, 0x14A
ENTRY, MODIFIER, SWITCH = 0x1D47B38, 0x1D5F2A2, 0x4C9A0
HOOKS = (ENTRY,MODIFIER,SWITCH)
BEFORE = tuple(bytes.fromhex(s) for s in (
    'ff32934201d000f097fc','0027ba2200973b003900','7943091920310870'))
DESCRIPTION = '出场时按我方濒死次数提高招式威力，每次一成，最多五成。'
MAGIC = b'SOV1'
NAMES = ('set','entry','modifier','switch','description')
# Pinned PercentToUQ4_12 rounds its percentage to nearest Q12 before addition.
MULTIPLIERS = tuple(4096+(4096*n*10+50)//100 for n in range(6))
DEPENDENCIES = (
    (0x1D47972,0x1D47984,'e3a700a40713ea56e9599ab7b43bd441a3527b48110716d49850694c793417b0'),
    (0x1D47B38,0x1D47B48,'1f77b9134e678393145ddc465b5028f84ebab205b132c3e1a1a84c3aef2d4e54'),
    (0x1D5F09C,0x1D5F0B8,'e24d3bcac6fa402c97428da45735e460c40f018932a1df483eca37d3926a826d'),
    (0x1D5F2A2,0x1D5F2AE,'f65acfa0e1e154e4fd54184dd1933c58ed7b05923fd38711c606deac94cfdc77'),
    (0x1D497B8,0x1D497BC,'8306d4d350fc48a6d1e17566ca2ce2eb6d2305ae74ac2312f569ab159602e167'),
    (0x1D5B0A4,0x1D5B0D8,'7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x4C99E,0x4C9AE,'2b55da96350383da49a2cb0ca8108fff334ccebf3ce4ec60e7b6f1503d5b0d1c'),
    (0x1D45ABC,0x1D45B54,'e1f2a8b0a33bb2acd80b7709f75219742d37947bfce44497246bda8ce6d54cdd'),
)


def set_counter():
    # r0=battler, r1=0..5. Every other nibble is retained.
    return _assemble([
        ('h',0xB510,0x0080),('ldr',2,tail.BATTLE_POINTER),('h',0x6812),
        ('ldr',3,CACHE),('h',0x18D2,0x8813,0x240F,0x4084,0x43A3,0x4081,0x430B,0x8013,0xBD10),
    ])


def entry(set_at,mapper):
    return _assemble([
        # Reconstruct the u16 ability displaced by the absolute jump. The
        # existing entry dispatcher has already applied eligibility/suppression.
        ('h',0x882B,0xB401),('ldr',0,ABILITY),('h',0x4283,0xBC01),('b',1,'old'),
        ('h',0x0038),*_call(mapper),('ldr',2,tail.BATTLE_POINTER),('h',0x6812),
        ('ldr',1,tail.FAINTS),('h',0x1852,0x5C11,0x2905),('b',9,'count'),
        ('h',0x2105),('label','count'),('h',0x000C,0x0038),*_call(set_at),
        ('h',0x2C00),('b',0,'done'),('h',0x0038),('ldr',1,ABILITY),*_call(0x09D73A55),
        # Existing native cleanup clears the entry-pending marker. This keeps
        # the activation silent while recording the actual active ability.
        ('label','done'),*_jump(0x09D48470),
        ('label','old'),('h',0x32FF,0x4293),('b',0,'equal'),*_jump(0x09D48470),
        ('label','equal'),*_jump(0x09D47B42),('label','call'),('h',0x4718),
    ])


def modifier(table):
    # The original attacker argument is native SP+12. This wrapper's saved
    # registers add20, keeping damage/AI calls independent of global selectors.
    return _assemble([
        ('h',0xB50F,0x9808),('ldr',1,ABILITY),*_call(0x09D497B9),
        ('h',0x2800),('b',0,'old'),('h',0x9808),*_call(0x09D5B0A5),
        ('h',0x2800),('b',0,'old'),
        ('ldr',3,tail.BATTLE_POINTER),('h',0x681B),('ldr',1,CACHE),
        ('h',0x5A59,0x9A08,0x0092,0x40D1,0x2207,0x4011,0x2905),('b',9,'valid'),
        ('h',0x2105),('label','valid'),('h',0x0049),('ldr',2,table),('h',0x5A54),
        ('label','old'),('h',0xBC0F,0xBC08,0x2700,0x22BA,0x9700,0x003B,0x0039),
        ('ldr',0,0x09D5F2AD),('h',0x4700),('label','call'),('h',0x4718),
    ])


def switch(set_at):
    return _assemble([
        ('h',0xB503,0x7830,0x2100),*_call(set_at),('h',0xBC07),
        # Replay the incoming mon's original ability-byte store.
        ('h',0x4379,0x1909,0x3120,0x7008),('ldr',3,0x0804C9A9),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def programs(addresses,mapper):
    at={key:GBA_BASE+value for key,value in addresses.items()}
    result={'set':set_counter(),'entry':entry(at['set'],mapper),
            'modifier':modifier(at['modifier']+len(modifier(0)))+struct.pack('<6H',*MULTIPLIERS),
            'switch':switch(at['set']),'description':encode_text(DESCRIPTION)}
    result['entry']+=MAGIC+struct.pack('<5I',*(at[key] for key in NAMES))
    return result


def hook(site,target):
    pointer=struct.pack('<I',GBA_BASE+target+1)
    size=len(BEFORE[HOOKS.index(site)])
    if site&2:return bytes.fromhex('014b1847c046')+pointer
    return bytes.fromhex('004b1847')+pointer+b'\xC0\x46'*((size-8)//2)


def _rules():
    root=Path(__file__).resolve().parents[2]/'references/ue56-upstream'
    for path,digest in tail.RULE_SOURCES.items():
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest:
            raise RomError('Supreme Overlord fixed source rule differs')
    text=(root/'src/battle_util.c').read_text(encoding='utf8')
    if ('supremeOverlordCounter = min(5, gBattleStruct->faintCounter[GetBattlerTrainer(battler)]);' not in text
            or 'return (4096 * percent + 50) / 100;' not in text
            or 'gBattleMons[battler].volatiles.supremeOverlordCounter * 10' not in text):
        raise RomError('Supreme Overlord fixed snapshot, cap or percentage rule differs')


def _source(rom):
    if rom.sha256!=VERIFIED_SHA256:raise RomError('Supreme Overlord source fingerprint differs')
    _rules()
    for start,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest:
            raise RomError('Supreme Overlord native source dependency differs')


def _dependencies(rom):
    _source(rom)
    for start,end,digest in DEPENDENCIES:
        raw=bytearray(rom.read(start,end-start))
        for site,before in zip(HOOKS,BEFORE):
            if start<=site and site+len(before)<=end:raw[site-start:site-start+len(before)]=before
        if start == 0x4C99E and hashlib.sha256(raw).hexdigest() != digest:
            from . import native_champions_mega as mega
            if mega.ARRIVE + 4 in mega.approved_references(rom):
                # This window crosses the reviewed follow-on Mega switch hook.
                first = mega.ARRIVE
                overlap_end = min(end, first + 8)
                raw[first-start:overlap_end-start] = rom.source[first:overlap_end]
        if hashlib.sha256(raw).hexdigest()!=digest:
            raise RomError('Supreme Overlord native entry, damage or switch dependency differs')
    if cud.SIZE!=0x14C or cud.TIMER!=0x148 or not cud.approved_storage(rom):
        raise RomError('Supreme Overlord requires Cud Chew 0x14C storage and its unused tail padding')
    cud._owned(rom)
    if not last.approved_references(rom):
        raise RomError('Supreme Overlord requires the complete native trainer faint-counter owner')
    return GBA_BASE+last._owner(rom)+last.MAPPER_OFFSET


def authorize(rom):
    _source(rom)
    for site,before in zip(HOOKS,BEFORE):
        if rom.source[site:site+len(before)]!=before:
            raise RomError('Supreme Overlord source hook differs')
        if not rom._writable(site,site+len(before)):
            rom.authorize(site,site+len(before),'Native Supreme Overlord cached faint boost')


def _owner(rom):
    from .ability_summary_text import matches_text
    mapper=_dependencies(rom)
    at=rom.pointer(ENTRY+4)-1
    directory=rom.read(at+len(entry(0,0)),24)
    if directory[:4]!=MAGIC:raise RomError('Supreme Overlord complete runtime directory differs')
    addresses=dict(zip(NAMES,(p-GBA_BASE for p in struct.unpack('<5I',directory[4:]))))
    if addresses['entry']!=at or len(set(addresses.values()))!=len(NAMES):
        raise RomError('Supreme Overlord runtime identities overlap')
    for key,data in programs(addresses,mapper).items():
        start=addresses[key]
        if (start<0 or start%4 or (start,start+len(data)) not in rom.allocations
                or (not matches_text(rom,start,data) if key=='description' else rom.read(start,len(data))!=data)):
            raise RomError('Supreme Overlord complete owned '+key+' payload differs')
    for site,key in zip(HOOKS,('entry','modifier','switch')):
        if rom.read(site,len(BEFORE[HOOKS.index(site)]))!=hook(site,addresses[key]):
            raise RomError('Supreme Overlord native dispatch differs')
    names,descs=rom.pointer(0x1C0),rom.pointer(0x1C4)
    if (decode_text(rom.read(names+13*ABILITY,13))!='大将'
            or rom.pointer(descs+4*ABILITY)!=addresses['description']):
        raise RomError('Supreme Overlord ability identity or description differs')
    return addresses


def approved_references(rom):
    try:
        addresses=_owner(rom)
        refs={site+(6 if site&2 else 4):GBA_BASE+addresses[key]+1
              for site,key in zip(HOOKS,('entry','modifier','switch'))}
        refs[rom.pointer(0x1C4)+4*ABILITY]=GBA_BASE+addresses['description']
        return refs
    except (RomError,ValueError,struct.error):return {}


def validate(project):
    rom=project.rom
    if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
    try:
        _owner(rom)
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Supreme Overlord: '+str(error)}]


def install(project):
    rom=project.rom
    authorize(rom)
    mapper=_dependencies(rom)
    names,descs=rom.pointer(0x1C0),rom.pointer(0x1C4)
    if (tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))!=BEFORE
            or decode_text(rom.read(names+13*ABILITY,13))!='大将'
            or decode_text(rom.read(rom.pointer(0x144)+11*SPECIES,11))!='仆刀将军'
            or ABILITY not in struct.unpack('<3H',rom.read(rom.pointer(0xFF21CC)+6*SPECIES,6))
            or decode_text(rom.read(rom.pointer(descs+4*ABILITY),100))!='效果待实现'):
        raise RomError('Supreme Overlord requires its existing inert ability and Kingambit identity')
    sizes={key:len(data) for key,data in programs(dict.fromkeys(NAMES,0),mapper).items()}
    with rom.transaction('Cache native trainer faint history for Supreme Overlord'):
        addresses={key:_allocate_best(rom,size,0,len(rom.data)) for key,size in sizes.items()}
        for key,data in programs(addresses,mapper).items():rom.write(addresses[key],data)
        for site,key in zip(HOOKS,('entry','modifier','switch')):rom.write(site,hook(site,addresses[key]))
        rom.write_pointer(descs+4*ABILITY,addresses['description'])
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'ability':ABILITY,'species':SPECIES,'addresses':addresses,'bytes':sum(sizes.values()),
            'largest_owner':max(sizes.values()),'cache_offset':CACHE,'cache_bytes':2,
            'new_heap_bytes':0,'max_faints':5,'boost_percent_per_faint':10,
            'entry_snapshot':True,'native_entry_popup':False}
