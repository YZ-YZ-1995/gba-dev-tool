"""Loaded Dice first-hit-only accuracy for the native Triple Kick and Triple Axel script."""
from . import loaded_dice
from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl
import struct
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

HOOK, NEAR, TARGET = 0x1D48D8A, 0x1D2F840, 0xA61F3C
BEFORE = bytes.fromhex('6420fcf7eefa')

def code():
    return _assemble([
        ('h',0xb50f),
        ('ldr',0,0x02024214),('h',0x6800),
        ('ldr',1,0x09d053b4),('h',0x4288),('b',0,'check'),
        ('ldr',1,0x09d053c6),('h',0x4288),('b',1,'normal'),
        ('label','check'),('ldr',0,0x02024480),('h',0x7800,0x2800),('b',0,'normal'),
        ('ldr',0,0x0202420b),('h',0x7800,0x2101),
        ('ldr',3,0x09d686a5),('bl','call'),('h',0x28de),('b',1,'normal'),
        ('h',0x2764,0xbc0f,0xbc08,0x469e,0x2000,0x4770),
        ('label','normal'),('h',0xbc0f,0xbc08,0x469e,0x2064),
        ('ldr',3,0x09d4536d),('h',0x4718),
        ('label','call'),('h',0x4718)])


def payload():
    return code()


def veneer():
    # r3 is overwritten by the native instruction immediately after this hook.
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + TARGET + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+6] != BEFORE
            or rom.source[0x1D053B4:0x1D053BB] != bytes.fromhex('01a854d0090000')
            or rom.source[0x1D053C6:0x1D053CD] != bytes.fromhex('01a854d0090000')):
        raise RomError('Loaded Dice requires the verified triple-hit accuracy path')
    if not rom._writable(HOOK, HOOK+6):
        rom.authorize(HOOK, HOOK+6, 'UE55 native accuracy calculation')


def approved_references(rom):
    """Allow only the veneer pointer of a complete, fingerprinted installation."""
    p = payload()
    try:
        from . import native_population_bomb
        new = native_population_bomb.approved_references(rom)
        if new:
            return {NEAR+4: GBA_BASE+TARGET+1}
        if (not loaded_dice.recognized(rom, loaded_dice.ITEM)
                or (TARGET, TARGET+len(p)) not in rom.allocations
                or (NEAR, NEAR+8) not in rom.allocations
                or rom.read(TARGET, len(p)) != p
                or rom.read(NEAR, 8) != veneer()
                or rom.read(HOOK, 6) != _bl(GBA_BASE+HOOK, GBA_BASE+NEAR)+bytes.fromhex('c046')):
            return {}
        return {NEAR+4: GBA_BASE+TARGET+1}
    except (RomError, ValueError):
        return {}


def accuracy_prefix_matches(rom):
    start = 0x1D48D04
    expected = rom.source[start:HOOK]
    actual = bytearray(rom.read(start, len(expected)))
    if actual == expected:
        return True
    from . import native_commander as commander
    try:
        commander.owner(rom)
    except (RomError, ValueError, struct.error):
        return False
    offset = commander.ACCURACY - start
    end = offset + len(commander.HOOKS[commander.ACCURACY])
    actual[offset:end] = expected[offset:end]
    return actual == expected


def validate(project):
    from .native_population_bomb import approved_references as population_references
    rom = project.rom
    if rom.read(HOOK, 6) == BEFORE:
        return []
    try:
        authorize(rom)
        if (not accuracy_prefix_matches(rom)
                or rom.read(HOOK+6, 0x1D48E60-HOOK-6) != rom.source[HOOK+6:0x1D48E60]
                or (rom.read(0x1D0530E,0x17A) != rom.source[0x1D0530E:0x1D05488]
                    and not population_references(rom))
                or not approved_references(rom)):
            raise RomError('accuracy handler, native script or reviewed code differs')
    except (RomError, ValueError) as error:
        return [{'severity':'error','message':'Loaded Dice triple-hit: '+str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if (rom.read(HOOK,6) != BEFORE or not loaded_dice.recognized(rom,loaded_dice.ITEM)):
        raise RomError('Loaded Dice triple-hit requires the installed base item and untouched hook')
    with rom.transaction('Apply Loaded Dice to Triple Kick and Triple Axel'):
        p = payload()
        rom.allocate(len(p),4,at=TARGET)
        rom.allocate(8,4,at=NEAR)
        rom.write(TARGET,p)
        rom.write(NEAR,veneer())
        rom.write(HOOK,_bl(GBA_BASE+HOOK,GBA_BASE+NEAR)+bytes.fromhex('c046'))
        errors=validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'payload':TARGET,'bytes':len(p),'veneer':NEAR}
