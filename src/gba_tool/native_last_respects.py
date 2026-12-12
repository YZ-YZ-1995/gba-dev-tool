"""Last Respects: native faint events and trainer-partitioned base power."""
import hashlib
from pathlib import Path
import struct
from . import battle_party_tail as tail
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS,DESCRIPTIONS
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble,_call,_jump

MOVE=941
ROW=bytes.fromhex('003207640a00000032000009')
DESCRIPTION='我方濒死次数越多，威力越大。'
FAINT_HOOK,POWER_HOOK=0x1D52F78,0x1D5EFD4
FAINT_BEFORE=bytes.fromhex('1b07134323600598')
POWER_BEFORE=bytes.fromhex('20001c80febdc046')
MAGIC=b'LR941V1\0'
# Actual native old-engine party-range consumer, position/link mapping, and faint
# dispatcher. No modern four-party RAM layout is copied into this older ROM.
DEPENDENCIES=((30748276, 30749032, 'e1f8673600ea715bb2d1d235f717998543c057e298e39b4e1ee50511b445c4bb'), (314288, 315152, '2681c68056cc868f9ceb4626b593d536e5dfbb8d5ac7ae34c81d0f5fa9f97780'), (682544, 682644, '5168d534abd3e2d0d0aa807c0dd3ef264353c98149562064274dbd140889c4df'), (448556, 448648, '08642b13065f850708c476886a9e2f8af454aae03390a6f6913e0b3ba461c709'), (30797778, 30797788, '63f6996e5f8f5f1397b22e2d11c37b3bef44ea78c6afb7c55e932e6019f64cc1'), (30797884, 30797888, 'bfc6ee57e8bbfc46246f5eac6696ee66e197e315062a07217311bac9a434dac5'))


def trainer_code():
    # Return a stable 0..3 trainer partition matching native Cmd_jumpifcantswitch.
    # In a normal double battle both battlers on one side share a trainer. For
    # multi/link, use native link-player/flank helpers, including tower asymmetry.
    return _assemble([
        ('h',0xB570,0x0004),*_call(0x080A6A30),('h',0x0005),
        ('ldr',6,0x02022FEC),('h',0x6836),('ldr',0,0x400000),
        ('h',0x4206),('b',0,'multi'),('h',0x0020,0x2102,0x4008),('b',14,'combine'),
        ('label','multi'),('h',0x2040,0x4206),('b',0,'two'),
        ('ldr',0,0x800000),('h',0x4206),('b',0,'link'),('h',0x2D00),('b',0,'link'),
        ('h',0x2000,0x2C01),('b',0,'combine'),('h',0x2002),('b',14,'combine'),
        ('label','link'),('h',0x0020),*_call(0x0806D864),*_call(0x0806D82C),('h',0x0040),('b',14,'combine'),
        ('label','two'),('ldr',0,0x8000),('h',0x4206),('b',0,'side'),
        ('h',0x2D00),('b',0,'side'),('h',0x2000,0x2C03),('b',1,'combine'),('h',0x2002),('b',14,'combine'),
        ('label','side'),('h',0x2000),('label','combine'),('h',0x4328,0xBD70),
        ('label','call'),('h',0x4718),
    ])


def faint_code(mapper):
    # The native successful faint path has already rejected absent/nonzero-HP
    # battlers, and has r3=gBitTable[active], r2=oldHitMarker, r4=&gHitMarker.
    # Count only before the original marker transitions from clear to set.
    return _assemble([
        ('h',0x071B,0xB51F,0x421A),('b',1,'restore'),
        ('ldr',0,0x02024064),('h',0x7800),*_call(mapper),
        ('ldr',2,tail.BATTLE_POINTER),('h',0x6812,0x2A00),('b',0,'restore'),
        ('ldr',1,tail.FAINTS),('h',0x1852,0x5C11,0x29FF),('b',0,'restore'),
        ('h',0x3101,0x5411),('label','restore'),('h',0xBC1F,0x4313,0x6023,0xBC08,0x469E,0x9805),
        # Restore the original next-script argument from native sp+0x14.
        *_jump(0x09D52F80),('label','call'),('h',0x4718),
    ])


def power_code(mapper):
    # The original move argument remains at native [sp]; r7 is the attacker on
    # Last Respects' unmodified default power branch. Final native modifiers,
    # global power store, return frame, and all other moves keep their order.
    return _assemble([
        ('h',0x9800),('ldr',0+1,MOVE),('h',0x4288),('b',1,'done'),
        ('h',0xB40C,0x0038),*_call(mapper),
        ('ldr',2,tail.BATTLE_POINTER),('h',0x6812,0x2A00),('b',0,'restore'),
        ('ldr',1,tail.FAINTS),('h',0x1852,0x5C10,0x2864),('b',9,'scale'),
        ('h',0x2064),('label','scale'),('h',0x3001,0x4344),
        ('label','restore'),('h',0xBC0C),('label','done'),('h',0x0020,0x801C,0xBDFE),
        ('label','call'),('h',0x4718),
    ])


FAINT_OFFSET=16
POWER_OFFSET=FAINT_OFFSET+len(faint_code(0))
MAPPER_OFFSET=POWER_OFFSET+len(power_code(0))
SIZE=MAPPER_OFFSET+len(trainer_code())


def program(at):
    mapper=GBA_BASE+at+MAPPER_OFFSET
    return MAGIC+struct.pack('<4H',SIZE,tail.FAINTS,MOVE,1)+faint_code(mapper)+power_code(mapper)+trainer_code()


def hook(at):return bytes.fromhex('00480047')+struct.pack('<I',GBA_BASE+at+1)


def _rules():
    root=Path(__file__).resolve().parents[2]/'references/ue56-upstream'
    path=root/'src/battle_util.c';raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=tail.RULE_SOURCES['src/battle_util.c']:
        raise RomError('Last Respects fixed rule source differs')
    text=raw.decode('utf8')
    if ('basePower += (basePower * min(100, gBattleStruct->faintCounter[GetBattlerTrainer(battlerAtk)]));' not in text
            or 'if (gBattleStruct->faintCounter[GetBattlerTrainer(battler)] < 255)' not in text):
        raise RomError('Last Respects fixed cap or faint event rule differs')


def _dependencies(rom):
    if rom.sha256!=VERIFIED_SHA256:raise RomError('Last Respects source fingerprint differs')
    _rules()
    for at,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[at:end]).hexdigest()!=digest:
            raise RomError('Last Respects native dependency source differs')
        current=bytearray(rom.read(at,end-at))
        for site,before in ((FAINT_HOOK,FAINT_BEFORE),(POWER_HOOK,POWER_BEFORE)):
            if at<=site and site+8<=end:current[site-at:site-at+8]=before
        if hashlib.sha256(current).hexdigest()!=digest:
            raise RomError('Last Respects native trainer/faint/power dependency differs')


def authorize(rom):
    _dependencies(rom)
    for site,before in ((FAINT_HOOK,FAINT_BEFORE),(POWER_HOOK,POWER_BEFORE)):
        if rom.source[site:site+8]!=before:raise RomError('Last Respects native hook differs')
        if not rom._writable(site,site+8):rom.authorize(site,site+8,'Native Last Respects event/power')


def _owner(rom):
    _dependencies(rom)
    if not tail.approved_extension(rom):raise RomError('Last Respects requires the reviewed battle party tail')
    raw=rom.read(FAINT_HOOK,8)
    at=struct.unpack_from('<I',raw,4)[0]-GBA_BASE-1-FAINT_OFFSET
    if (at<0 or at%4 or raw!=hook(at+FAINT_OFFSET)
            or rom.read(POWER_HOOK,8)!=hook(at+POWER_OFFSET)
            or (at,at+SIZE) not in rom.allocations or rom.read(at,SIZE)!=program(at)):
        raise RomError('Last Respects complete owned runtime differs')
    return at


def approved_references(rom):
    try:
        at=_owner(rom);descriptions=rom.pointer(0x1C3EFC)
        cell=descriptions+(MOVE-1)*4;desc=rom.pointer(cell);text=encode_text(DESCRIPTION)
        stats=rom.pointer(0x1CC)
        if ((desc,desc+len(text)) not in rom.allocations or rom.read(desc,len(text))!=text
                or rom.read(stats+MOVE*12,12)!=ROW
                or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+4:ANIMATIONS+8]):return {}
        return {FAINT_HOOK+4:GBA_BASE+at+FAINT_OFFSET+1,
                POWER_HOOK+4:GBA_BASE+at+POWER_OFFSET+1,cell:GBA_BASE+desc}
    except (ValueError,RomError,struct.error):return {}


def recognize(rom,ident,row,animation):
    return ident==MOVE and row==ROW and animation==rom.source[ANIMATIONS+4:ANIMATIONS+8] and bool(approved_references(rom))


def validate(project):
    rom=project.rom
    if rom.read(FAINT_HOOK,8)==FAINT_BEFORE and rom.read(POWER_HOOK,8)==POWER_BEFORE:return []
    try:
        _owner(rom)
        if not approved_references(rom):raise RomError('Last Respects move, default animation or description differs')
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Last Respects: '+str(error)}]


def install(project):
    rom,manager=project.rom,project.move_addition
    authorize(rom)
    if (not tail.approved_extension(rom) or rom.read(FAINT_HOOK,8)!=FAINT_BEFORE or rom.read(POWER_HOOK,8)!=POWER_BEFORE
            or manager.layout['count']<=MOVE or rom.read(manager.offset('stats')+MOVE*12,12)!=ROW
            or project.adapter.get_record('moves',MOVE)['name'].strip()!='扫墓'
            or rom.read(ANIMATIONS+MOVE*4,4)!=rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(manager.offset('descriptions')+(MOVE-1)*4)!=struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE):
        raise RomError('Last Respects requires its untouched numeric slot and native battle tail')
    with rom.transaction('Count native trainer-party faint events for Last Respects'):
        at=_allocate_best(rom,SIZE,0,len(rom.data));rom.write(at,program(at))
        for site,offset in ((FAINT_HOOK,FAINT_OFFSET),(POWER_HOOK,POWER_OFFSET)):rom.write(site,hook(at+offset))
        text=encode_text(DESCRIPTION);desc=_allocate_best(rom,len(text),0,len(rom.data));rom.write(desc,text)
        rom.write_pointer(manager.offset('descriptions')+(MOVE-1)*4,desc)
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'move':MOVE,'runtime':at,'runtime_bytes':SIZE,'description':desc,'counter_offset':tail.FAINTS,
            'counter_trainers':4,'base_power':50,'power_cap':5050,'counter_saturates':255,
            'shared_party_mapper':'Native Cmd_jumpifcantswitch trainer partitions; side/link-player/flank helpers'}
