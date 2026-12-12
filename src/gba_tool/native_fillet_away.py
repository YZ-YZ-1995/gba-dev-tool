"""Fillet Away: reuse native half-HP and multi-stat battle commands."""
import struct
from . import gen9
from .adapters import encode_text
from .gimmighoul_evolution import _assemble
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE, EFFECT = 955, 349, 216
COMMAND = 0x1D79E44 + 12 + 0x4A * 4
EFFECT_POINTER = 0x1D04548 + EFFECT * 4
COMMAND_BEFORE = bytes.fromhex('3d64d609')
EFFECT_BEFORE = bytes.fromhex('5d66d009')
NUMERIC_ROW = bytes.fromhex('000000000a00000032000209')
ROW = bytes.fromhex('d80000000a001000080d0220')
TEMPLATE_ROW = bytes.fromhex('060010001400100008050210')
SCRIPT = bytes.fromhex('00831c00411a9f2d08834a001a9f2d080203090a0b010c01831d00cc6dd009284e8a2d08')
DESCRIPTION = '消耗半血，大幅提高攻击、特攻和速度。'
ARENA, SIZE = 0x15E9D54, 172
# shortcut: borrow Dragon Dance's animation until Fillet Away has dedicated art.


def code():
    return _assemble([
        ('ldr',0,0x20241ea),('h',0x8800),('ldr',1,MOVE),('h',0x4288),('b',0,'fillet'),
        ('ldr',3,0x09d6643d),('h',0x4718),('label','fillet'),('h',0xb510),
        ('ldr',0,0x202420b),('h',0x7800,0x2158,0x4348),('ldr',1,0x2024084),
        ('h',0x1809,0x8d8a,0x0852,0x2a00),('b',1,'half'),('h',0x2201),('label','half'),
        ('h',0x8d09,0x4291),('b',9,'fail'),('ldr',0,0x20241f0),('h',0x6002),
        ('ldr',0,0x2024214),('h',0x6801,0x3104,0x6001,0xbd10),('label','fail'),
        ('ldr',3,0x09d65c65),('bl','call'),('h',0xbd10),('label','call'),('h',0x4718)])


def payload():
    data = code() + SCRIPT + encode_text(DESCRIPTION)
    if len(data) > SIZE:
        raise RomError('Fillet Away payload exceeds its reserved recovery')
    return data + bytes([0xff]) * (SIZE - len(data))


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[COMMAND:COMMAND+4] != COMMAND_BEFORE
            or rom.source[EFFECT_POINTER:EFFECT_POINTER+4] != EFFECT_BEFORE
            or rom.source[STATS+TEMPLATE*12:STATS+(TEMPLATE+1)*12] != TEMPLATE_ROW
            or rom.source[0x1d05fe3:0x1d06000] != bytes.fromhex('00831c00411a9f2d0841f65fd009284e8a2d080203090a831d00cc6dd0')):
        raise RomError('Fillet Away requires verified native stat and HP commands')
    for at in (COMMAND,EFFECT_POINTER):
        if not rom._writable(at,at+4):
            rom.authorize(at,at+4,'Fillet Away native battle dispatch')


def recognize(rom, ident, row, animation):
    return (ident == MOVE and row == ROW and rom.sha256 == VERIFIED_SHA256
            and animation == rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
            and (ARENA,ARENA+len(code())) in rom.allocations
            and (ARENA+len(code()),ARENA+len(code())+len(SCRIPT)) in rom.allocations
            and (ARENA+len(code())+len(SCRIPT),ARENA+len(code())+len(SCRIPT)+len(encode_text(DESCRIPTION))) in rom.allocations
            and rom.read(ARENA,len(payload())-2) == payload()[:-2]
            and rom.read(COMMAND,4) == struct.pack('<I',GBA_BASE+ARENA+1)
            and rom.read(EFFECT_POINTER,4) == struct.pack('<I',GBA_BASE+ARENA+len(code())))


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        if rom.read(COMMAND,4) == COMMAND_BEFORE and rom.read(EFFECT_POINTER,4) == EFFECT_BEFORE:
            return []
        if not manager.active or manager.layout['count'] <= MOVE:
            raise RomError('Fillet Away hooks lack the allocated move')
        if (not recognize(rom,MOVE,rom.read(manager.offset('stats')+MOVE*12,12),rom.read(ANIMATIONS+MOVE*4,4))
                or rom.pointer(manager.offset('descriptions')+(MOVE-1)*4) != ARENA+len(code())+len(SCRIPT)
                or any(rom.read(manager.offset('stats')+i*12,1)[0] == EFFECT
                       for i in range(manager.layout['count']) if i != MOVE)):
            raise RomError('Fillet Away code, script, move or description differs')
        return []
    except (RomError,struct.error) as exc:
        return [{'severity':'error','message':'Fillet Away: '+str(exc)}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key']=='fillet_away')
    baseline = struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0] - GBA_BASE
    at = manager.offset('stats') + MOVE*12
    desc = manager.offset('descriptions') + (MOVE-1)*4
    authorize(rom)
    if (source['fields'] != {'power':0,'accuracy':0,'pp':10,'priority':0}
            or source['type_name'] != 'NORMAL' or source['category_name'] != 'STATUS'
            or source['target'] != 'TARGET_USER' or source['reference_effect'] != 'EFFECT_STAT_CHANGE_HALF_HP'
            or project.adapter.get_record('moves',MOVE)['name'].strip() != '甩肉'
            or rom.read(at,12) != NUMERIC_ROW or rom.read(COMMAND,4) != COMMAND_BEFORE
            or rom.read(EFFECT_POINTER,4) != EFFECT_BEFORE or rom.pointer(desc) != baseline
            or rom.read(ANIMATIONS+MOVE*4,4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or any(rom.read(manager.offset('stats')+i*12,1)[0] == EFFECT for i in range(manager.layout['count']))):
        raise RomError('Fillet Away pinned slot or native command differs')
    with rom.transaction('Reuse half HP and stat changes for Fillet Away'):
        rom.allocate(len(code()),4,at=ARENA)
        rom.allocate(len(SCRIPT),4,at=ARENA+len(code()))
        text = encode_text(DESCRIPTION)
        rom.allocate(len(text),4,at=ARENA+len(code())+len(SCRIPT))
        rom.write(ARENA,code())
        rom.write(ARENA+len(code()),SCRIPT)
        rom.write(ARENA+len(code())+len(SCRIPT),text)
        rom.write_pointer(COMMAND,ARENA+1)
        rom.write_pointer(EFFECT_POINTER,ARENA+len(code()))
        rom.write(at,ROW)
        rom.write(ANIMATIONS+MOVE*4,rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        rom.write_pointer(desc,ARENA+len(code())+len(SCRIPT))
        if validate(project):
            raise RomError('Fillet Away failed its native validation')
    return {'move':MOVE,'arena':ARENA,'size':SIZE,'limitations':['borrowed animation','full battle unverified']}

