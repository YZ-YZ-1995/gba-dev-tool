"""Reuse Sucker Punch's target check and the native priority calculation."""
import struct

from . import gen9
from .adapters import encode_text
from .gimmighoul_evolution import _assemble
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 1005, 389
COMMAND, EFFECT = 0x1D79E44 + 12 + 4 * 0x30, 0x1D04548 + 217 * 4
FIRST, SCRIPT_AT, TEXT_AT = 0xAD4998, 0xAD4A10, 0xAD4A2C
ROW = bytes.fromhex('d94101640f64000313000009')
BEFORE = bytes.fromhex('004101640f00000333000009')
SCRIPT = bytes.fromhex('008324008330001a9f2d088391000002015e8a2d08000028be60d009')
DESCRIPTION = '对手使用先制攻击时先出手，使其畏缩。'
# shortcut: retain the default animation until dedicated art exists.


def program():
    return _assemble([('h',0xb5f0),('ldr',4,0x02024214),('h',0x6825),('ldr',3,0x09d65b9d),('bl','call'),('h',0x6826,0x1d2f,0x42be),('b',1,'done'),('ldr',0,0x020241ea),('h',0x8800),('ldr',1,MOVE),('h',0x4288),('b',1,'done'),('ldr',1,0x0202420c),('h',0x7809),('ldr',2,0x02024218),('h',0x6812,0x2380,0x18d2,0x5c52,0x2358,0x434b,0x0052,0x189b),('ldr',0,0x02024090),('h',0x18c0,0x8800),('ldr',3,0x09d497e1),('bl','call'),('h',0x2800),('b',12,'done'),('h',0x0028),('ldr',3,0x09d3806b),('bl','call'),('h',0x6020),('label','done'),('h',0xbdf0),('label','call'),('h',0x4718)])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[COMMAND:COMMAND+4] != bytes.fromhex('9d5bd609')
            or rom.source[EFFECT:EFFECT+4] != bytes.fromhex('7f66d009')):
        raise RomError('Upper Hand native command or unused effect differs')
    rom.authorize(COMMAND, COMMAND+4, 'UE55 Upper Hand native command')
    rom.authorize(EFFECT, EFFECT+4, 'UE55 Upper Hand battle effect')


def approved_references(rom):
    """Return only pointers owned by the complete, exact installed program."""
    spans = ((FIRST, program()), (SCRIPT_AT, SCRIPT), (TEXT_AT, encode_text(DESCRIPTION)))
    description = rom.pointer(0x1C3EFC) + (MOVE-1)*4
    if (rom.read(COMMAND,4) != struct.pack('<I',GBA_BASE+FIRST+1)
            or rom.read(EFFECT,4) != struct.pack('<I',GBA_BASE+SCRIPT_AT)
            or rom.read(description,4) != struct.pack('<I',GBA_BASE+TEXT_AT)
            or any((at,at+len(data)) not in rom.allocations or rom.read(at,len(data)) != data for at,data in spans)):
        return {}
    return {COMMAND:GBA_BASE+FIRST+1, EFFECT:GBA_BASE+SCRIPT_AT,
            description:GBA_BASE+TEXT_AT}


def recognize(rom, ident, row, animation):
    return (ident == MOVE and row == ROW
            and animation == rom.source[ANIMATIONS+4:ANIMATIONS+8]
            and bool(approved_references(rom)))


def validate(project):
    rom, manager = project.rom, project.move_addition
    if rom.read(COMMAND,4) == rom.source[COMMAND:COMMAND+4] and rom.read(EFFECT,4) == rom.source[EFFECT:EFFECT+4]:
        return []
    try:
        stats = manager.offset('stats')
        desc = rom.pointer(manager.offset('descriptions')+(MOVE-1)*4)
        text = encode_text(DESCRIPTION)
        if (not recognize(rom,MOVE,rom.read(stats+MOVE*12,12),rom.read(ANIMATIONS+MOVE*4,4))
                or (desc,desc+len(text)) not in rom.allocations or rom.read(desc,len(text)) != text
                or 1005 not in project.native_move_traits.layout['sheer_force']['members']
                or any(rom.read(stats+i*12,1) == b'\xd9' for i in range(manager.layout['count']) if i != MOVE)):
            raise RomError('program, move, description, traits or effect ownership differs')
    except (RomError,struct.error,ValueError) as error:
        return [{'severity':'error','message':f'Upper Hand: {error}'}]
    return []


def install(project):
    rom, manager = project.rom, project.move_addition
    stats = manager.offset('stats')
    description = manager.offset('descriptions')+(MOVE-1)*4
    source = next(row for row in gen9.load_pack()['moves'] if row['key'] == 'upper_hand')
    if (source['fields'] != {'power':65,'accuracy':100,'pp':15,'priority':3}
            or source['reference_effect'] != 'EFFECT_UPPER_HAND'
            or source['type_name'] != 'FIGHTING' or source['category_name'] != 'PHYSICAL'
            or source['target'] != 'TARGET_SELECTED'
            or project.adapter.get_record('moves',MOVE)['name'].strip() != '快手还击'
            or rom.read(COMMAND,4) != rom.source[COMMAND:COMMAND+4]
            or rom.read(EFFECT,4) != rom.source[EFFECT:EFFECT+4]
            or rom.read(stats+MOVE*12,12) != BEFORE
            or rom.read(ANIMATIONS+MOVE*4,4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(description) != struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE
            or any(rom.read(stats+i*12,1) == b'\xd9' for i in range(manager.layout['count']))):
        raise RomError('Upper Hand source data or effect slot differs')
    table = project.native_move_traits.layout['sheer_force']
    if table['members'][172] != 907 or table['members'][187] != 907 or MOVE in table['members']:
        raise RomError('Upper Hand requires the reviewed redundant Sheer Force entry')
    authorize(rom)
    with rom.transaction('Install Upper Hand using native priority checks'):
        for at,data in ((FIRST,program()),(SCRIPT_AT,SCRIPT)):
            rom.allocate(len(data),at=at)
            rom.write(at,data)
        rom.write_pointer(COMMAND,FIRST+1)
        rom.write_pointer(EFFECT,SCRIPT_AT)
        rom.write(stats+MOVE*12,ROW)
        rom.write(table['offset']+187*2,struct.pack('<H',MOVE))
        text = encode_text(DESCRIPTION)
        where = rom.allocate(len(text),at=TEXT_AT)
        rom.write(where,text)
        rom.write_pointer(description,where)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move':MOVE,'code':FIRST,'script':SCRIPT_AT,'description':where}
