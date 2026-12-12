"""Use the native Hail weather slot for modern snow and Snowscape 970.

The existing weather flags, five/eight-turn timer, weather suppression, ability
and move consumers remain shared. Old Hail now also means modern snow: no chip
damage, and Ice Pokemon's selected Defense receives the native 1.5 multiplier.
"""
import hashlib
from pathlib import Path
import struct

from . import gen9
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE, TEMPLATE = 970, 258
NUMERIC_ROW = bytes.fromhex('00000f000500000032000209')
ROW = bytes.fromhex('a4000f000500100000000209')
TEMPLATE_ROW = bytes.fromhex('a4000f000a00100000000209')
DESCRIPTION = '降雪五回合，冰属性宝可梦的防御提高。'
CHIP, DEFENSE = 0x1D533CC, 0x1D5FD92
BEFORE_CHIP = bytes.fromhex('b4d0')
AFTER_CHIP = bytes.fromhex('b4e7')
BEFORE_DEFENSE = bytes.fromhex('3f220499200001f0b4fd')
MAGIC = b'SNOWV1\0\0'
DEPENDENCIES = ((30749032, 30749280, '0c2ce665e61537e9bfb6e344ead19be65e654701140dca24fe85044b9799cb48'), (30749460, 30749752, 'ef29cc4747ba789c57ad5292e188b98ccf865635ddb98bd86012acde215c99f3'), (30801204, 30801308, 'aa46ad9efd22fdbc6341bddfea44ba4c47789610c7b04cb35d6acf072eddfda1'), (30694228, 30694264, '6ae1d7c8646d14e7b365664af5a8d767c449982081607378eb24593eadea0a40'), (30716308, 30716372, '64193e1d2b1c067a14a414543bfc399aacbb378f0641e205831d3b5b4541c8b1'), (30808324, 30808428, '7d9dfdd58ccfe7905c4473c9d8992657420043edf37ab319fbe01f61437e75cf'), (30794418, 30794468, '8d6bbd29eb82c7e2637f3aeb8ef691abd198755fb0d0ed82e5fc61fd42732a7b'), (30427341, 30427354, '46f61992da635a1e5dac7ed2170370409400d763fbc0c31ecdc6b9f9bd8736c4'))


def defense():
    # r6 is the original stat selector, including Psyshock and Wonder Room;
    # zero selects Defense. r4 is still the defender here, before item branches
    # reuse that register. r5 is the native fixed-point modifier accumulator.
    return _assemble([
        ('h', 0xB50F, 0x2E00), ('b', 1, 'normal'),
        ('ldr', 0, 0x020243CC), ('h', 0x8800, 0x21C0, 0x0049, 0x4208),
        ('b', 0, 'normal'), *_call(0x09D45B54), ('h', 0x2800),
        ('b', 0, 'normal'), ('h', 0x0020, 0x210F),
        *_call(0x09D4B194), ('h', 0x2800), ('b', 0, 'normal'),
        ('h', 0x0028, 0x21C0, 0x0149), *_call(0x09D5E2B2),
        ('h', 0x0005), ('label', 'normal'), ('h', 0xBC0F, 0xBC08, 0x469E),
        # Reproduce the complete ten overwritten bytes, including the native
        # defender ability query. Original frame SP+0x10 is restored first.
        ('h', 0x223F, 0x9904, 0x0020), *_call(0x09D61904),
        *_jump(0x09D5FD9C), ('label', 'call'), ('h', 0x4718),
    ])


SIZE = 16 + len(defense())


def program():
    return MAGIC + struct.pack('<4H', SIZE, MOVE, TEMPLATE, 1) + defense()


def hook(at):
    # Native site is 2 mod 4: align the literal at DEFENSE+6 rather than +4.
    return bytes.fromhex('01480047c046') + struct.pack('<I', GBA_BASE + at + 17)


def _rules():
    root = Path(__file__).resolve().parents[2]
    raw = (root/'references/ue56-upstream/src/battle_util.c').read_bytes()
    if hashlib.sha256(raw).hexdigest() != '7aa77ee929a02edebd76f388213d4d70d9d3aa7a1e65eebe1a2409d7300a4273':
        raise RomError('Snow fixed upstream defense rule differs')
    source = next(x for x in gen9.load_pack()['moves'] if x['key']=='snowscape')
    if (source['fields'] != {'power':0,'accuracy':0,'pp':5,'priority':0}
            or source['reference_effect'] != 'EFFECT_WEATHER'
            or source['type_name'] != 'ICE' or source['category_name'] != 'STATUS'):
        raise RomError('Snowscape Champions rule differs')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Snow source fingerprint differs')
    _rules()
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Snow native source dependency differs')
        current = bytearray(rom.read(start,end-start))
        for site,before in ((CHIP,BEFORE_CHIP),(DEFENSE,BEFORE_DEFENSE)):
            if start<=site and site+len(before)<=end:
                current[site-start:site-start+len(before)] = before
        if start==0x1D61904 and current[:8]!=rom.source[start:start+8]:
            from . import covert_cloak
            if not covert_cloak.recognized(rom,covert_cloak.ITEM):
                raise RomError('Snow native ability query replacement is not a complete approved owner')
            current[:8] = rom.source[start:start+8]
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Snow native weather/type/defense dependency differs')
    if rom.read(0x1D77440,4) != rom.source[0x1D77440:0x1D77444]:
        from . import native_chilly_reception
        if not native_chilly_reception.approved_weather_command(rom):
            raise RomError('Snow Hail command replacement is not a complete approved owner')
    if rom.read(0x1D047D8,4) != rom.source[0x1D047D8:0x1D047DC]:
        raise RomError('Snow native Hail dispatch differs')


def authorize(rom):
    _dependencies(rom)
    for site,before in ((CHIP,BEFORE_CHIP),(DEFENSE,BEFORE_DEFENSE)):
        if rom.source[site:site+len(before)] != before:
            raise RomError('Snow native hook source differs')
        if not rom._writable(site,site+len(before)):
            rom.authorize(site,site+len(before),'Native modern snow weather')


def _owner(rom):
    _dependencies(rom)
    raw = rom.read(DEFENSE,10)
    at = struct.unpack_from('<I',raw,6)[0]-GBA_BASE-17
    if (at<0 or at%4 or raw!=hook(at) or rom.read(CHIP,2)!=AFTER_CHIP
            or (at,at+SIZE) not in rom.allocations or rom.read(at,SIZE)!=program()):
        raise RomError('Snow complete owned runtime differs')
    return at


def approved_references(rom):
    try:
        at = _owner(rom)
        stats,descs = rom.pointer(0x1CC),rom.pointer(0x1C3EFC)
        cell = descs+(MOVE-1)*4;desc = rom.pointer(cell);text = encode_text(DESCRIPTION)
        if (rom.read(stats+MOVE*12,12)!=ROW
                or rom.read(stats+TEMPLATE*12,12)!=TEMPLATE_ROW
                or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
                or (desc,desc+len(text)) not in rom.allocations or rom.read(desc,len(text))!=text):
            return {}
        return {DEFENSE+6:GBA_BASE+at+17,cell:GBA_BASE+desc,
                ANIMATIONS+MOVE*4:struct.unpack_from('<I',rom.source,ANIMATIONS+TEMPLATE*4)[0]}
    except (ValueError,RomError,struct.error):
        return {}


def recognize(rom,ident,row,animation):
    return (ident==MOVE and row==ROW
            and animation==rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
            and bool(approved_references(rom)))


def validate(project):
    rom = project.rom
    if rom.read(CHIP,2)==BEFORE_CHIP and rom.read(DEFENSE,10)==BEFORE_DEFENSE:
        return []
    try:
        _owner(rom)
        if not approved_references(rom):
            raise RomError('Snowscape move, old Hail, animation or description differs')
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Snow: '+str(error)}]


def install(project):
    rom,manager = project.rom,project.move_addition
    authorize(rom)
    cell = manager.offset('descriptions')+(MOVE-1)*4
    if (rom.read(CHIP,2)!=BEFORE_CHIP or rom.read(DEFENSE,10)!=BEFORE_DEFENSE
            or manager.layout['count']<=MOVE
            or rom.read(manager.offset('stats')+MOVE*12,12)!=NUMERIC_ROW
            or rom.read(manager.offset('stats')+TEMPLATE*12,12)!=TEMPLATE_ROW
            or project.adapter.get_record('moves',MOVE)['name'].strip()!='雪景'
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(cell)!=struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE):
        raise RomError('Snowscape requires its untouched numeric slot and native Hail')
    with rom.transaction('Reuse native Hail as modern snow for Snowscape'):
        at = _allocate_best(rom,SIZE,0,len(rom.data));rom.write(at,program())
        rom.write(DEFENSE,hook(at));rom.write(CHIP,AFTER_CHIP)
        rom.write(manager.offset('stats')+MOVE*12,ROW)
        rom.write(ANIMATIONS+MOVE*4,rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        text = encode_text(DESCRIPTION);desc = _allocate_best(rom,len(text),0,len(rom.data))
        rom.write(desc,text);rom.write_pointer(cell,desc)
        issues = validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'move':MOVE,'runtime':at,'runtime_bytes':SIZE,'description':desc,
            'native_weather_slot':'Hail now represents modern snow',
            'turns':5,'icy_rock_turns':8,'chip_damage':False,'ice_defense_multiplier':1.5}
