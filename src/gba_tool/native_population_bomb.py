"""Population Bomb using the native triple-hit loop and a shared Dice/Skill Link path."""
import struct
from . import loaded_dice, loaded_dice_special, native_spicy_extract
from .adapters import encode_text
from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE = 947
TARGET, COUNTER, ACCURACY, TEXT = 0xA545EC, 0xA61FC0, 0xA61F3C, 0xA5462C
COUNTER_SCRIPT, ACCURACY_SCRIPT = GBA_BASE+TARGET+20, GBA_BASE+TARGET+51
EFFECT, BRANCH, OPCODE = 0x1D04548, 0x1D053AF, 0x1D77354
ORIGINAL_EFFECT, ORIGINAL_OPCODE = 0x09D060B6, 0x09D539B1
DESCRIPTION = '逐次判定命中，连续攻击最多十次。'
ROW = bytes.fromhex('0014005a0a00000033000009')


def script(ice=False):
    cond = lambda yes: b'\x2a\x00'+struct.pack('<IHI',0x020241ea,MOVE,yes)
    go = lambda address: b'\x28'+struct.pack('<I',address)
    wrapper = cond(GBA_BASE+TARGET+17) + go((GBA_BASE+0xAD4A50) if ice else ORIGINAL_EFFECT)
    setup = bytes.fromhex('0002038d0a8e2e8a44020200') + go(0x09d05375)
    branch = cond(GBA_BASE+TARGET+51) + go(0x09d053d3)
    accuracy = bytes.fromhex('01a854d0090000') + go(0x09d053d3)
    return wrapper+setup+branch+accuracy

def counter_code():
    return _assemble([
      ('h',0xb510),('ldr',4,0x02024214),('h',0x6820),
      ('ldr',1,COUNTER_SCRIPT),('h',0x4288),('b',1,'old'),
      ('ldr',0,0x0202420b),('h',0x7800,0x215c),
      ('ldr',3,0x09d497b9),('bl','call'),('h',0x2800),('b',1,'ten'),
      ('ldr',0,0x0202420b),('h',0x7800,0x2101),
      ('ldr',3,0x09d686a5),('bl','call'),('h',0x28de),('b',1,'ten'),
      ('h',0x2007),('ldr',3,0x09d4536d),('bl','call'),('h',0x3004,0x2800),('b',1,'save'),
      ('label','ten'),('h',0x200a),
      ('label','save'),('ldr',1,0x02024212),('h',0x7008,0x6820,0x3002,0x6020,0xbd10),
      ('label','old'),('h',0xbc10,0xbc08,0x469e),('ldr',3,0x09d539b1),('h',0x4718),
      ('label','call'),('h',0x4718)])


def accuracy_code():
    return _assemble([
      ('h',0xb50f),('ldr',0,0x02024214),('h',0x6800),
      ('ldr',1,0x09d053b4),('h',0x4288),('b',0,'check'),
      ('ldr',1,0x09d053c6),('h',0x4288),('b',0,'check'),
      ('ldr',1,ACCURACY_SCRIPT),('h',0x4288),('b',1,'normal'),
      ('label','check'),('ldr',0,0x02024480),('h',0x7800,0x2800),('b',0,'normal'),
      ('ldr',0,0x0202420b),('h',0x7800,0x215c),('ldr',3,0x09d497b9),('bl','call'),
      ('h',0x2800),('b',1,'success'),
      ('ldr',0,0x0202420b),('h',0x7800,0x2101),('ldr',3,0x09d686a5),('bl','call'),
      ('h',0x28de),('b',1,'normal'),
      ('label','success'),('h',0x2764,0xbc0f,0xbc08,0x469e,0x2000,0x4770),
      ('label','normal'),('h',0xbc0f,0xbc08,0x469e,0x2064),
      ('ldr',3,0x09d4536d),('h',0x4718),('label','call'),('h',0x4718)])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[EFFECT:EFFECT+4] != struct.pack('<I',ORIGINAL_EFFECT)
            or rom.source[BRANCH:BRANCH+5] != bytes.fromhex('28d353d009')
            or rom.source[OPCODE:OPCODE+4] != struct.pack('<I',ORIGINAL_OPCODE)):
        raise RomError('Population Bomb requires the verified native script dispatch')
    for start, length in ((EFFECT,4),(BRANCH,5),(OPCODE,4)):
        if not rom._writable(start,start+length):
            rom.authorize(start,start+length,'UE55 Population Bomb native dispatch')


def approved_references(rom):
    """References into recovered maps, only after verifying the full installation."""
    try:
        from . import native_ice_spinner
        ice = bool(native_ice_spinner.approved_references(rom))
        sc, counter, accuracy, desc = script(ice),counter_code(),accuracy_code(),encode_text(DESCRIPTION)
        description_table = rom.pointer(0x1C3EFC)
        description_ref = description_table+(MOVE-1)*4
        stats = rom.pointer(0x1CC)
        allocs = ((TARGET,TARGET+len(sc)),(COUNTER,COUNTER+len(counter)),
                  (ACCURACY,ACCURACY+len(accuracy)),(TEXT,TEXT+len(desc)),
                  (loaded_dice_special.NEAR,loaded_dice_special.NEAR+8))
        if (not loaded_dice.recognized(rom,loaded_dice.ITEM)
                or not native_spicy_extract.approved_references(rom)
                or any(span not in rom.allocations for span in allocs)
                or rom.read(TARGET,len(sc)) != sc or rom.read(COUNTER,len(counter)) != counter
                or rom.read(ACCURACY,len(accuracy)) != accuracy or rom.read(TEXT,len(desc)) != desc
                or rom.read(loaded_dice_special.NEAR,8) != loaded_dice_special.veneer()
                or rom.read(loaded_dice_special.HOOK,6) != loaded_dice_special._bl(
                    GBA_BASE+loaded_dice_special.HOOK,GBA_BASE+loaded_dice_special.NEAR)+bytes.fromhex('c046')
                or rom.read(EFFECT,4) != struct.pack('<I',GBA_BASE+TARGET)
                or rom.read(BRANCH,5) != b'\x28'+struct.pack('<I',GBA_BASE+TARGET+34)
                or rom.read(OPCODE,4) != struct.pack('<I',GBA_BASE+COUNTER+1)
                or rom.read(stats+MOVE*12,12) != ROW or rom.pointer(description_ref) != TEXT
                or rom.read(0x1D0530E,BRANCH-0x1D0530E) != rom.source[0x1D0530E:BRANCH]
                or rom.read(BRANCH+5,0x1D054D0-BRANCH-5) != rom.source[BRANCH+5:0x1D054D0]
                or not loaded_dice_special.accuracy_prefix_matches(rom)
                or rom.read(loaded_dice_special.HOOK+6,0x1D48E60-loaded_dice_special.HOOK-6) != rom.source[loaded_dice_special.HOOK+6:0x1D48E60]):
            return {}
        return {TARGET+8:GBA_BASE+TARGET+17, TARGET+42:GBA_BASE+TARGET+51,
                ACCURACY+104:GBA_BASE+TARGET+51, COUNTER+88:GBA_BASE+TARGET+20,
                EFFECT:GBA_BASE+TARGET, BRANCH+1:GBA_BASE+TARGET+34,
                description_ref:GBA_BASE+TEXT, OPCODE:GBA_BASE+COUNTER+1,
                loaded_dice_special.NEAR+4:GBA_BASE+ACCURACY+1}
    except (RomError,ValueError,struct.error):
        return {}


def validate(project):
    rom=project.rom
    if rom.read(EFFECT,4) == struct.pack('<I',ORIGINAL_EFFECT):
        return []
    try:
        authorize(rom)
        if (rom.read(0x1D0530E,BRANCH-0x1D0530E) != rom.source[0x1D0530E:BRANCH]
                or rom.read(BRANCH+5,0x1D054D0-BRANCH-5) != rom.source[BRANCH+5:0x1D054D0]
                or not approved_references(rom)):
            raise RomError('script, code, move data or exact references differ')
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Population Bomb: '+str(error)}]
    return []


def install(project):
    rom=project.rom
    authorize(rom)
    if (loaded_dice_special.validate(project) or not loaded_dice_special.approved_references(rom)
            or not native_spicy_extract.approved_references(rom)
            or rom.read(EFFECT,4) != struct.pack('<I',ORIGINAL_EFFECT)
            or rom.read(BRANCH,5) != bytes.fromhex('28d353d009')
            or rom.read(OPCODE,4) != struct.pack('<I',ORIGINAL_OPCODE)
            or project.adapter.get_record('moves',MOVE)['name'].strip() != '鼠数儿'
            or rom.read(rom.pointer(0x1CC)+MOVE*12,12) != ROW
            or rom.read(rom.pointer(0x1C3EFC)+(MOVE-1)*4,4) != rom.source[0x1D2AD00:0x1D2AD04]):
        raise RomError('Population Bomb requires the unmodified move and installed Dice and Spicy Extract')
    sc,counter,accuracy,desc=script(),counter_code(),accuracy_code(),encode_text(DESCRIPTION)
    with rom.transaction('Reuse native multi-hit loop for Population Bomb'):
        rom.release(ACCURACY,ACCURACY+len(loaded_dice_special.code()))
        for at,data in ((ACCURACY,accuracy),(COUNTER,counter),(TARGET,sc),(TEXT,desc)):
            rom.allocate(len(data),4,at=at)
            rom.write(at,data)
        rom.write_pointer(EFFECT,TARGET)
        rom.write(BRANCH,b'\x28'+struct.pack('<I',GBA_BASE+TARGET+34))
        rom.write(OPCODE,struct.pack('<I',GBA_BASE+COUNTER+1))
        rom.write_pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4,TEXT)
        issues=validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'script':TARGET,'script_bytes':len(sc),'counter':COUNTER,'accuracy':ACCURACY}
