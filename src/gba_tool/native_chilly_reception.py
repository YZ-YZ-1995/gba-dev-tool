"""Chilly Reception reuses Hail then the native ordinary switch-in sequence.

Only command C8 is wrapped. The shared Hail effect script/command remains exact
for other moves. Chilly Reception sets weather before testing reserve members,
and uses effect Hail rather than Baton Pass, so native switching clears stages
and volatile state. No new battle RAM or controller implementation is added.
"""
import hashlib
from pathlib import Path
import struct

from . import gen9, native_snowscape as snow
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

MOVE = 968
COMMAND = 0x1D77440
BEFORE = bytes.fromhex('6931d509')
NUMERIC_ROW = bytes.fromhex('00000f000a00000032000209')
ROW = bytes.fromhex('a4000f000a00100000000209')
DESCRIPTION = '降雪后换下自己，不传递能力变化或替身。'
MAGIC = b'CHILLV1\0'
HAIL_COMMAND = 0x09D048CE
MOVE_END = 0x082D8A4E
WEATHER_PREFIX = bytes.fromhex('0203090a1348c85c08124000412673d009')
SWITCH_TAIL = bytes.fromhex('50011c9f2d08e2013a51010258014c014d0173011003004e01013a5201284e8a2d08')
DEPENDENCIES = ((30749032, 30749280, '0c2ce665e61537e9bfb6e344ead19be65e654701140dca24fe85044b9799cb48'), (313822, 313898, '54e756e6e41d9f7dcc0485447fe2f14cdc1fe3d964f868fb5c8a3f546c8e201f'), (238252, 238280, '9c91c48690e46580c4b75a301f78bda2aaa6f7aae54068b33136ccfd8790721a'), (314288, 315152, '2681c68056cc868f9ceb4626b593d536e5dfbb8d5ac7ae34c81d0f5fa9f97780'))


def command(script):
    return _assemble([
        ('ldr',0,0x020241EA),('h',0x8800),('ldr',1,MOVE),
        ('h',0x4288),('b',1,'old'),
        ('ldr',0,0x02024214),('h',0x6800),('ldr',1,HAIL_COMMAND),
        ('h',0x4288),('b',1,'old'),('h',0xB510),
        # Always execute the real weather command first, including native
        # Icy Rock, duration and weather-form work. A failed weather change
        # must still continue to the original switch availability check.
        *_call(0x09D53168),('ldr',4,0x02024214),('h',0x6820),
        ('ldr',1,HAIL_COMMAND+1),('h',0x4288),('b',0,'continue'),
        ('ldr',0,0x02024337),('h',0x2102,0x7001),
        ('label','continue'),('ldr',0,script),('h',0x6020),('ldr',0,0x0202427C),
        ('h',0x7801,0x22D6,0x4011,0x7001,0xBD10),
        ('label','old'),('ldr',3,0x09D53169),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


SCRIPT_OFFSET = 16 + len(command(0))
SCRIPT_SIZE = len(WEATHER_PREFIX)+14+6+len(SWITCH_TAIL)
SIZE = (SCRIPT_OFFSET+SCRIPT_SIZE+3)&~3


def program(at):
    # Arena/no reserve goes straight to native MoveEnd, after weather/messages.
    script = (WEATHER_PREFIX + struct.pack('<BBIII',0x2B,4,0x02022FEC,0x04000000,MOVE_END)
              + struct.pack('<BBI',0x4F,0x81,MOVE_END)
              + SWITCH_TAIL[:2]+struct.pack('<I',MOVE_END)+SWITCH_TAIL[6:])
    raw = (MAGIC+struct.pack('<4H',SIZE,MOVE,SCRIPT_OFFSET,1)
           + command(GBA_BASE+at+SCRIPT_OFFSET)+script)
    return raw+b'\xFF'*(SIZE-len(raw))


def _rules():
    root = Path(__file__).resolve().parents[2]
    path = root/'references/ue56-upstream/data/battle_scripts_1.s'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!='c82562428997e1d54b37254c86ec84695381a16b4c7e50a9feeaa52988daacd0':
        raise RomError('Chilly Reception fixed weather-and-switch source differs')
    source = next(x for x in gen9.load_pack()['moves'] if x['key']=='chilly_reception')
    if (source['fields']!={'power':0,'accuracy':0,'pp':10,'priority':0}
            or source['reference_effect']!='EFFECT_WEATHER_AND_SWITCH'
            or source['type_name']!='ICE' or source['category_name']!='STATUS'):
        raise RomError('Chilly Reception fixed numeric rule differs')


def _dependencies(rom):
    if rom.sha256!=VERIFIED_SHA256:
        raise RomError('Chilly Reception source fingerprint differs')
    _rules()
    for start,end,digest in DEPENDENCIES:
        if (hashlib.sha256(rom.source[start:end]).hexdigest()!=digest
                or hashlib.sha256(rom.read(start,end-start)).hexdigest()!=digest):
            raise RomError('Chilly Reception native weather/switch dependency differs')
    if (rom.read(0x1D048D4,len(WEATHER_PREFIX))!=WEATHER_PREFIX
            or rom.read(0x2D9ACE,len(SWITCH_TAIL))!=SWITCH_TAIL
            or rom.read(0x1D047D8,4)!=rom.source[0x1D047D8:0x1D047DC]
            or rom.pointer(0x4CAD0)!=rom.pointer(0x4E9F0)):
        raise RomError('Chilly Reception original weather/switch script or move-table consumer differs')


def authorize(rom):
    _dependencies(rom)
    if rom.source[COMMAND:COMMAND+4]!=BEFORE:
        raise RomError('Chilly Reception source Hail command differs')
    if not rom._writable(COMMAND,COMMAND+4):
        rom.authorize(COMMAND,COMMAND+4,'Native Chilly Reception weather-and-switch command')


def _owner(rom):
    # This core owner check intentionally does not call snow: snow uses it to
    # approve its shared C8 command after this extension, without recursion.
    _dependencies(rom)
    at = rom.pointer(COMMAND)-17
    if (at<0 or at%4 or (at,at+SIZE) not in rom.allocations
            or rom.read(at,SIZE)!=program(at)):
        raise RomError('Chilly Reception complete owned command/script differs')
    stats,descs = rom.pointer(0x1CC),rom.pointer(0x1C3EFC)
    cell = descs+(MOVE-1)*4;desc = rom.pointer(cell);text=encode_text(DESCRIPTION)
    if (rom.read(stats+MOVE*12,12)!=ROW
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+snow.TEMPLATE*4:ANIMATIONS+(snow.TEMPLATE+1)*4]
            or (desc,desc+len(text)) not in rom.allocations or rom.read(desc,len(text))!=text):
        raise RomError('Chilly Reception move, native Hail animation or description differs')
    return at,cell,desc


def approved_weather_command(rom):
    try:
        _owner(rom)
        return True
    except (ValueError,RomError,struct.error):
        return False


def approved_references(rom):
    try:
        at,cell,desc = _owner(rom)
        if not snow.approved_references(rom):return {}
        return {COMMAND:GBA_BASE+at+17,cell:GBA_BASE+desc,
                ANIMATIONS+MOVE*4:struct.unpack_from('<I',rom.source,ANIMATIONS+snow.TEMPLATE*4)[0]}
    except (ValueError,RomError,struct.error):
        return {}


def recognize(rom,ident,row,animation):
    return (ident==MOVE and row==ROW
            and animation==rom.source[ANIMATIONS+snow.TEMPLATE*4:ANIMATIONS+(snow.TEMPLATE+1)*4]
            and bool(approved_references(rom)))


def validate(project):
    rom = project.rom
    if rom.read(COMMAND,4)==BEFORE:return []
    try:
        _owner(rom)
        if not approved_references(rom):raise RomError('Chilly Reception requires complete modern snow')
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Chilly Reception: '+str(error)}]


def install(project):
    rom,manager = project.rom,project.move_addition
    authorize(rom)
    cell = manager.offset('descriptions')+(MOVE-1)*4
    if (not snow.approved_references(rom) or rom.read(COMMAND,4)!=BEFORE
            or manager.layout['count']<=MOVE
            or rom.read(manager.offset('stats')+MOVE*12,12)!=NUMERIC_ROW
            or project.adapter.get_record('moves',MOVE)['name'].strip()!='冷笑话'
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(cell)!=struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE):
        raise RomError('Chilly Reception requires numeric slot and approved modern snow')
    with rom.transaction('Reuse native Hail and ordinary switching for Chilly Reception'):
        at = _allocate_best(rom,SIZE,0,len(rom.data));rom.write(at,program(at))
        rom.write_pointer(COMMAND,at+17)
        rom.write(manager.offset('stats')+MOVE*12,ROW)
        rom.write(ANIMATIONS+MOVE*4,rom.source[ANIMATIONS+snow.TEMPLATE*4:ANIMATIONS+(snow.TEMPLATE+1)*4])
        text = encode_text(DESCRIPTION);desc = _allocate_best(rom,len(text),0,len(rom.data))
        rom.write(desc,text);rom.write_pointer(cell,desc)
        issues = validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'move':MOVE,'runtime':at,'runtime_bytes':SIZE,'description':desc,
            'native_weather':'modern snow in old Hail slot','native_switch':'non-Baton Pass effect',
            'weather_before_switch_check':True,'extra_ram':0}
