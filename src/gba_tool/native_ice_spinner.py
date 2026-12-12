"""Ice Spinner reuses the native Steel Roller terrain command after damage."""
import struct

from . import native_population_bomb as pop
from .adapters import encode_text
from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE = 948
SCRIPT, HELPER, TEXT = 0xAD4A50, 0x1D88D30, 0xAD4AA0
HOOK = 0x1D67D6E
SOURCE_SCRIPT = bytes.fromhex('015e8a2d0800000203040507090a0e5c003a0b000c000d1240000f1240001900000000000083d8001a9f2d08')
ROW = bytes.fromhex('00500f640f00000033000009')
DESCRIPTION = '攻击后消除场地。'
# shortcut: retain the default move animation until dedicated art is available.


def program():
    return _assemble([('ldr',2,MOVE),('h',0x4293),('b',0,'done'),
                      ('ldr',2,875),('h',0x4293),('label','done'),('h',0x4770)])


def script():
    branch = b'\x2a\x00'+struct.pack('<IHI',0x020241ea,MOVE,GBA_BASE+SCRIPT+17)
    original = b'\x28'+struct.pack('<I',pop.ORIGINAL_EFFECT)
    no_terrain = b'\x29\x05'+struct.pack('<IBI',0x020300d5,0x1e,0x082d8a4e)
    return branch+original+SOURCE_SCRIPT+no_terrain+b'\x28'+struct.pack('<I',0x09d062cf)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+4] != bytes.fromhex('634a9342')
            or rom.source[0x1d062a3:0x1d062cf] != SOURCE_SCRIPT):
        raise RomError('Ice Spinner requires the verified terrain command')
    if not rom._writable(HOOK,HOOK+4):
        rom.authorize(HOOK,HOOK+4,'UE55 Ice Spinner native terrain command')


def approved_references(rom):
    try:
        desc = rom.pointer(0x1c3efc)+(MOVE-1)*4
        spans = ((SCRIPT,script()),(HELPER,program()),(TEXT,encode_text(DESCRIPTION)))
        if (any((at,at+len(data)) not in rom.allocations or rom.read(at,len(data)) != data for at,data in spans)
                or rom.read(HOOK,4) != _bl(GBA_BASE+HOOK,GBA_BASE+HELPER)
                or any(rom.read(a,b-a) != rom.source[a:b] for a,b in
                       ((0x1d67d20,HOOK),(HOOK+4,0x1d67ee8),(0x1d062a3,0x1d062ef)))
                or rom.read(pop.TARGET,len(pop.script(True))) != pop.script(True)
                or rom.read(rom.pointer(0x1cc)+MOVE*12,12) != ROW
                or rom.pointer(desc) != TEXT):
            return {}
        return {pop.TARGET+13:GBA_BASE+SCRIPT, SCRIPT+8:GBA_BASE+SCRIPT+17,
                desc:GBA_BASE+TEXT}
    except (RomError,ValueError,struct.error):
        return {}


def validate(project):
    rom=project.rom
    if (rom.read(HOOK,4) == rom.source[HOOK:HOOK+4]
            and rom.read(pop.TARGET+13,4) != struct.pack('<I',GBA_BASE+SCRIPT)):
        return []
    try:
        authorize(rom)
        if not approved_references(rom):
            raise RomError('script, terrain hook, move data or owned allocations differ')
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Ice Spinner: '+str(error)}]
    return []


def install(project):
    rom=project.rom
    authorize(rom)
    stats=rom.pointer(0x1cc)
    desc=rom.pointer(0x1c3efc)+(MOVE-1)*4
    if (not pop.approved_references(rom) or rom.read(pop.TARGET,len(pop.script())) != pop.script()
            or rom.read(HOOK,4) != rom.source[HOOK:HOOK+4]
            or rom.read(stats+MOVE*12,12) != ROW
            or project.adapter.get_record('moves',MOVE)['name'].strip() != '冰旋'):
        raise RomError('Ice Spinner requires the reviewed move and native Population Bomb')
    with rom.transaction('Install Ice Spinner using native terrain command'):
        for at,data in ((SCRIPT,script()),(HELPER,program()),(TEXT,encode_text(DESCRIPTION))):
            rom.allocate(len(data),4,at=at)
            rom.write(at,data)
        rom.write(HOOK,_bl(GBA_BASE+HOOK,GBA_BASE+HELPER))
        rom.write(pop.TARGET+13,struct.pack('<I',GBA_BASE+SCRIPT))
        rom.write_pointer(desc,TEXT)
        issues=validate(project)+pop.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move':MOVE,'script':SCRIPT,'helper':HELPER,'description':TEXT}
