"""Shed Tail: native Substitute payment and ordinary switching, only Sub passes.

No battle RAM is added. The incoming-data wrapper preserves the outgoing
Substitute flag/HP in callee-saved registers across the complete native normal
switch. All eight stages and other volatile state use normal native clearing.
"""
import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace

from . import gen9
from . import native_metronome_bans
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE, TEMPLATE = 967, 164
EFFECT, COMMAND, SWITCH = 0x1D046C8,0x1D77390,0x4C904
HOOKS = (EFFECT,COMMAND,SWITCH)
BEFORE = (bytes.fromhex('09942d08'),bytes.fromhex('fd210508'),bytes.fromhex('f0b596b068480068'))
NUMERIC_ROW = bytes.fromhex('000000000a00000032000209')
ROW = bytes.fromhex('600000000a00100008000209')
DESCRIPTION = '消耗一半最大HP，制造替身并换下，只传递替身。'
MAGIC = b'SHEDV1\0\0'
SUBSTITUTE = 0x01000000
DISABLES = 0x020242BC
PREFIX = bytes.fromhex('0003023a1d01000000013e942d08')
SUCCESS = bytes.fromhex('090a0b010c0113d8c85c08124000')
SWITCH_TAIL = bytes.fromhex('50011c9f2d08e2013a51010258014c014d0173011003004e01013a5201284e8a2d08')
DEPENDENCIES = ((336380, 336568, 'e91a271b1cc8e37890a436f255a756c78feefaf6fab8675ab6786f1a043ea93c'), (313604, 313618, '577a56fdff572096efb35b22304302f69be7954e19d78326857ed485339fbc81'), (313822, 313898, '54e756e6e41d9f7dcc0485447fe2f14cdc1fe3d964f868fb5c8a3f546c8e201f'), (238252, 238280, '9c91c48690e46580c4b75a301f78bda2aaa6f7aae54068b33136ccfd8790721a'), (314028, 314044, '0ff4719ffb38331a23ede69ef3445b947818a9a152534e0cf79b89952081a6f7'), (314288, 315152, '2681c68056cc868f9ceb4626b593d536e5dfbb8d5ac7ae34c81d0f5fa9f97780'), (30752060, 30752164, 'a9180488d36afc014378c8cbb7ddeb0f6cf3621b82af643253e3cee60abef7f3'))


def substitute(special,script):
    return _assemble([
        ('ldr',0,0x020241EA),('h',0x8800),('ldr',1,MOVE),('h',0x4288),('b',1,'old'),
        ('ldr',0,0x02024214),('h',0x6800),('ldr',1,script),('h',0x4288),('b',1,'old'),
        ('h',0xB510),*_call(special),
        ('ldr',0,0x02024337),('h',0x7800,0x2800),('b',1,'done'),
        # Native payment is still the full rounded-up half, while the actual
        # substitute has half that HP. Correct it before any animation/update.
        ('ldr',0,0x020241F0),('h',0x6800,0x0840),
        ('ldr',1,0x0202420B),('h',0x7809,0x221C,0x4351),
        ('ldr',2,DISABLES+10),('h',0x1889,0x7008),
        ('label','done'),('h',0xBD10),
        ('label','old'),('ldr',3,0x080521FD),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def special():
    # Start with the original SetSubstitute frame/register contract, changing
    # only its initial cost. Its original HP test, flags, messages, native HP
    # damage value and script advance then run without a substitute reimplementation.
    return _assemble([
        ('h',0xB5F0),('ldr',7,0x02024084),('ldr',6,0x0202420B),
        ('h',0x7830,0x2558,0x4368,0x19C3,0x8D98,0x3001,0x0841,0x2900),
        ('b',1,'ready'),('h',0x2101),('label','ready'),('h',0x000A),
        # r3 must retain the BattlePokemon pointer for the original HP test.
        ('ldr',4,0x08052217),('h',0x4720),
    ])


def switch(trampoline,script):
    return _assemble([
        ('ldr',0,0x020241EA),('h',0x8800),('ldr',1,MOVE),('h',0x4288),('b',1,'old'),
        ('ldr',0,0x02024214),('h',0x6800),('ldr',1,script),('h',0x4288),('b',1,'old'),
        ('h',0xB5F0,0x2001),*_call(0x0803F3CC),('h',0x0007),
        ('h',0x2158,0x4348),('ldr',1,0x020240D4),('h',0x1840,0x6804),
        ('ldr',1,SUBSTITUTE),('h',0x400C,0x0038,0x211C,0x4348),
        ('ldr',1,DISABLES+10),('h',0x1846,0x7835),*_call(trampoline),
        ('h',0x2C00),('b',0,'done'),('h',0x7035,0x0038,0x2158,0x4348),
        ('ldr',1,0x020240D4),('h',0x1840,0x6801,0x4321,0x6001),
        ('label','done'),('h',0xBDF0),
        ('label','old'),('ldr',3,trampoline|1),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def trampoline():
    # Exact displaced native prologue; no callback inside the function changes.
    return _assemble([
        ('h',0xB5F0,0xB096),('ldr',0,0x02024068),('h',0x6800),
        *_jump(0x0804C90C),
    ])


COMMAND_OFFSET = 16
SPECIAL_OFFSET = COMMAND_OFFSET+len(substitute(0,0))
SWITCH_OFFSET = SPECIAL_OFFSET+len(special())
TRAMPOLINE_OFFSET = SWITCH_OFFSET+len(switch(0,0))
DISPATCH_OFFSET = TRAMPOLINE_OFFSET+len(trampoline())
BODY_OFFSET = DISPATCH_OFFSET+17
SUB_IN_BODY = len(PREFIX)+14+6
SUCCESS_IN_BODY = SUB_IN_BODY+1+11+5
SWITCH_IN_BODY = SUCCESS_IN_BODY+len(SUCCESS)+16
BODY_SIZE = SUCCESS_IN_BODY+len(SUCCESS)+len(SWITCH_TAIL)
SIZE = (BODY_OFFSET+BODY_SIZE+3)&~3


def program(at):
    base = GBA_BASE+at
    body = (PREFIX+struct.pack('<BBIII',0x2B,4,0x02022FEC,0x04000000,0x082D9F1C)
            +struct.pack('<BBI',0x4F,0x81,0x082D9F1C)+b'\x9C'
            +struct.pack('<BBIBI',0x29,1,0x02024337,1,base+BODY_OFFSET+SUCCESS_IN_BODY)
            +b'\x28'+struct.pack('<I',0x082D9423)+SUCCESS+SWITCH_TAIL)
    dispatch = (struct.pack('<BBIHI',0x2A,0,0x020241EA,MOVE,base+BODY_OFFSET)
                +b'\x28'+struct.pack('<I',0x082D9409))
    raw = (MAGIC+struct.pack('<4H',SIZE,MOVE,BODY_OFFSET,1)
           +substitute(base+SPECIAL_OFFSET,base+BODY_OFFSET+SUB_IN_BODY)+special()
           +switch(base+TRAMPOLINE_OFFSET,base+BODY_OFFSET+SWITCH_IN_BODY)
           +trampoline()+dispatch+body)
    if len(raw)>SIZE:raise RomError('Shed Tail runtime geometry differs')
    return raw+b'\xFF'*(SIZE-len(raw))


def hook(at):
    return bytes.fromhex('00480047')+struct.pack('<I',GBA_BASE+at+SWITCH_OFFSET+1)


def _rules():
    root = Path(__file__).resolve().parents[2]/'references/ue56-upstream'
    rules = (
        ('src/battle_script_commands.c','9579fa769ca54d9851f819d7c45d665179ac2cb6fc6a93ad58fa69a7cf583bc7'),
        ('src/battle_main.c','2d00729bf89dbcd215b611e5793818677c42b4f935fd8737b93e74e88f0c34c6'),
        ('data/battle_scripts_1.s','c82562428997e1d54b37254c86ec84695381a16b4c7e50a9feeaa52988daacd0'),
    )
    for path,digest in rules:
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest:
            raise RomError('Shed Tail fixed source rule differs')
    moves=(root.parent/'scarlet-violet/src_data_moves_info.h').read_bytes()
    if hashlib.sha256(moves).hexdigest()!='31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f':
        raise RomError('Shed Tail fixed Metronome rule differs')
    entry = next(x for x in gen9.load_pack()['moves'] if x['key']=='shed_tail')
    if (entry['fields']!={'power':0,'accuracy':0,'pp':10,'priority':0}
            or entry['reference_effect']!='EFFECT_SHED_TAIL'
            or entry['type_name']!='NORMAL' or entry['category_name']!='STATUS'):
        raise RomError('Shed Tail fixed numeric rule differs')


def _dependencies(rom):
    if rom.sha256!=VERIFIED_SHA256:raise RomError('Shed Tail source fingerprint differs')
    _rules()
    bans=native_metronome_bans
    if (MOVE not in bans.ADDED or rom.read(bans.HOOK,4)==bans.CALL
            or bans.validate(SimpleNamespace(rom=rom))
            or rom.read(0x1D53DA4,4)!=bytes.fromhex('cc6fd709')):
        raise RomError('Shed Tail requires the existing complete native Metronome rejection list')
    for start,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest:
            raise RomError('Shed Tail native source dependency differs')
        current = bytearray(rom.read(start,end-start))
        if start<=SWITCH and SWITCH+8<=end:
            current[SWITCH-start:SWITCH-start+8]=BEFORE[2]
        if start<=bans.HOOK and bans.HOOK+4<=end:
            current[bans.HOOK-start:bans.HOOK-start+4]=bans.CALL
        if hashlib.sha256(current).hexdigest()!=digest:
            raise RomError('Shed Tail native substitute/ordinary-switch dependency differs')
    if (rom.read(0x2D9409,len(PREFIX))!=PREFIX
            or rom.read(0x2D942B,len(SUCCESS))!=SUCCESS
            or rom.read(0x2D9ACE,len(SWITCH_TAIL))!=SWITCH_TAIL
            or rom.pointer(0x4CAD0)!=rom.pointer(0x4E9F0)):
        raise RomError('Shed Tail original substitute/switch script or move-table selector differs')


def authorize(rom):
    # Project authorizes source spans before replaying the installed journal.
    # Current-runtime dependencies belong to install/_owner, after replay.
    if rom.sha256!=VERIFIED_SHA256:raise RomError('Shed Tail source fingerprint differs')
    _rules()
    for start,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest:
            raise RomError('Shed Tail native source dependency differs')
    for site,before in zip(HOOKS,BEFORE):
        if rom.source[site:site+len(before)]!=before:
            raise RomError('Shed Tail source hook differs')
        if not rom._writable(site,site+len(before)):
            rom.authorize(site,site+len(before),'Native Shed Tail substitute and ordinary switch')


def _owner(rom):
    _dependencies(rom)
    at = rom.pointer(COMMAND)-COMMAND_OFFSET-1
    if (at<0 or at%4 or (at,at+SIZE) not in rom.allocations or rom.read(at,SIZE)!=program(at)
            or rom.pointer(EFFECT)!=at+DISPATCH_OFFSET or rom.read(SWITCH,8)!=hook(at)):
        raise RomError('Shed Tail complete owned runtime or dispatch differs')
    stats,descs=rom.pointer(0x1CC),rom.pointer(0x1C3EFC)
    cell=descs+(MOVE-1)*4;desc=rom.pointer(cell);text=encode_text(DESCRIPTION)
    if (rom.read(stats+MOVE*12,12)!=ROW or rom.read(stats+TEMPLATE*12,12)!=ROW
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
            or (desc,desc+len(text)) not in rom.allocations or rom.read(desc,len(text))!=text):
        raise RomError('Shed Tail move, native substitute animation or description differs')
    return at,cell,desc


def approved_references(rom):
    try:
        at,cell,desc=_owner(rom)
        return {COMMAND:GBA_BASE+at+COMMAND_OFFSET+1,EFFECT:GBA_BASE+at+DISPATCH_OFFSET,
                SWITCH+4:GBA_BASE+at+SWITCH_OFFSET+1,cell:GBA_BASE+desc,
                ANIMATIONS+MOVE*4:struct.unpack_from('<I',rom.source,ANIMATIONS+TEMPLATE*4)[0]}
    except (ValueError,RomError,struct.error):return {}


def recognize(rom,ident,row,animation):
    return (ident==MOVE and row==ROW
            and animation==rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
            and bool(approved_references(rom)))


def validate(project):
    rom=project.rom
    if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
    try:
        _owner(rom)
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Shed Tail: '+str(error)}]


def install(project):
    rom,manager=project.rom,project.move_addition
    authorize(rom)
    _dependencies(rom)
    cell=manager.offset('descriptions')+(MOVE-1)*4
    if (tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))!=BEFORE
            or manager.layout['count']<=MOVE
            or rom.read(manager.offset('stats')+MOVE*12,12)!=NUMERIC_ROW
            or rom.read(manager.offset('stats')+TEMPLATE*12,12)!=ROW
            or project.adapter.get_record('moves',MOVE)['name'].strip()!='断尾'
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(cell)!=struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE):
        raise RomError('Shed Tail requires numeric slot and untouched native substitute')
    with rom.transaction('Reuse native Substitute and normal switching for Shed Tail'):
        at=_allocate_best(rom,SIZE,0,len(rom.data));rom.write(at,program(at))
        rom.write_pointer(EFFECT,at+DISPATCH_OFFSET);rom.write_pointer(COMMAND,at+COMMAND_OFFSET+1)
        rom.write(SWITCH,hook(at));rom.write(manager.offset('stats')+MOVE*12,ROW)
        rom.write(ANIMATIONS+MOVE*4,rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        text=encode_text(DESCRIPTION);desc=_allocate_best(rom,len(text),0,len(rom.data))
        rom.write(desc,text);rom.write_pointer(cell,desc)
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'move':MOVE,'runtime':at,'runtime_bytes':SIZE,'description':desc,
            'hp_cost':'ceil(maxHP/2)','substitute_hp':'floor(cost/2)',
            'native_switch':'ordinary clearing, only Substitute restored','extra_ram':0}
