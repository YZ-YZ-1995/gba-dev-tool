"""Reuse UE55's hit dispatcher and Toxic Spikes layer update for Toxic Debris."""
import struct

from .adapters import decode_text, encode_text
from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError

ABILITY = 369
NEAR, FIRST = 0x15DC37C, 0xA7E708
SECOND, SCRIPT, TEXT = 0xA7E77C, 0xA7E7DC, 0xA7E7F0
DESCRIPTION = '受物理攻击撒毒菱。'
LEGACY_SECOND, LEGACY_SCRIPT, LEGACY_TEXT = 0xA7E768, 0xA7E7C8, 0xA7E7DC
LEGACY_DESCRIPTION = '受到物理攻击时在对面撒毒菱。'
SCRIPT_BYTES = bytes.fromhex('39200041766dd00913a03dd709124000838d003f')


def first(original, bypass, *, legacy=False):
    # UE55's helper returns the actual physical/special category for Photon Geyser.
    category = ([('h',0x8818,0x0005,0x210c,0x4348),
        ('ldr',1,0x080001cc),('h',0x6809,0x1840,0x7a86,0x2e02),('b',2,'abort'),
        ('h',0x0028),('ldr',3,0x09d6196d),('bl','call'),('h',0x4030,0x2800)]
        if not legacy else [('h',0x8818,0x210c,0x4348),
        ('ldr',1,0x080001cc),('h',0x6809,0x1840,0x7a80,0x2800)])
    data = _assemble([('ldr',3,ABILITY),('h',0x429c),('b',0,'new'),
        ('ldr',3,384),('h',0x429c),('ldr',3,original+5),('h',0x4718),
        ('label','new'),('h',0xb5ff),('ldr',3,0x020241ea)] + category + [('b',1,'abort'),
        ('ldr',6,0x0202420b),('ldr',3,bypass|1),('bl','call'),('b',1,'abort'),
        ('h',0xf000,0xf800),('label','abort'),('h',0xbcff,0xbc08,0x469e),
        ('ldr',3,0x09d4854d),('h',0x4718),('label','call'),('h',0x4718)])
    off = data.index(bytes.fromhex('00f000f8'))
    out = bytearray(data)
    out[off:off+4] = _bl(GBA_BASE+FIRST+off, GBA_BASE+(LEGACY_SECOND if legacy else SECOND))
    return bytes(out)


def second(*, legacy=False):
    # Reuse Toxic Spikes' native layer bits on the attacker's side.
    return _assemble([('h',0x7830),('ldr',3,0x080a6a31),('bl','call'),
        ('h',0x2109,0x4348),('ldr',1,0x02024218),('h',0x6809,0x1840,0x30c0,0x7883,0x220c,0x401a,0x2a0c),('b',0,'abort'),
        ('h',0x2204,0x4213),('b',0,'layer1'),('h',0x1892),('label','layer1'),('h',0x4313,0x7083),
        ('ldr',3,0x02024332),('h',0x2202,0x715a,0xbcff,0xbc08,0x469e),
        ('ldr',0,GBA_BASE+(LEGACY_SCRIPT if legacy else SCRIPT)),('ldr',3,0x09d48541),('h',0x4718),
        ('label','abort'),('h',0xbcff,0xbc08,0x469e),('ldr',3,0x09d4854d),('h',0x4718),
        ('label','call'),('h',0x4718)])


def veneer():
    return struct.pack('<HHI', 0x4b00, 0x4718, GBA_BASE+FIRST+1)


def spicy_original(project):
    from . import spicy_spray
    raw = project.rom.read(spicy_spray.HOOKS[0], len(spicy_spray.BEFORE[0]))
    if raw[:4] != bytes.fromhex('004b1847'):
        raise RomError('Toxic Debris needs the installed Spicy Spray dispatcher')
    return struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1


def patched_spicy(project, at, expected):
    try:
        return bool(approved_references(project.rom, project=project)) and at == spicy_original(project) and (
            project.rom.read(at, len(expected)) == _bl(GBA_BASE+at, GBA_BASE+NEAR)+expected[4:])
    except (RomError, ValueError, struct.error):
        return False


def approved_references(rom, project=None):
    """Whitelist only pointers belonging to the exact installed extension."""
    try:
        from . import spicy_spray
        hook = rom.read(spicy_spray.HOOKS[0], len(spicy_spray.BEFORE[0]))
        if hook[:4] != bytes.fromhex('004b1847'):
            return {}
        original = struct.unpack_from('<I', hook, 4)[0] - GBA_BASE - 1
        # Resolve the already validated shared substitute helper from its own hook.
        from . import toxic_chain, toxic_chain_bypass
        from .rocky_payload import _bl_target
        near = _bl_target(GBA_BASE+toxic_chain.HOOKS[0], rom.read(toxic_chain.HOOKS[0],4))-GBA_BASE
        target = struct.unpack('<I',rom.read(near+4,4))[0]-GBA_BASE-1
        bypass = _bl_target(GBA_BASE+target+toxic_chain_bypass.OFFSET,
                            rom.read(target+toxic_chain_bypass.OFFSET,4))
        ext = bypass-GBA_BASE
        if ((ext,ext+len(toxic_chain_bypass.code())) not in rom.allocations
                or rom.read(ext,len(toxic_chain_bypass.code())) != toxic_chain_bypass.code()):
            return {}
        base = spicy_spray.code(False,bypass)
        expected = _bl(GBA_BASE+original,GBA_BASE+NEAR)+base[4:]
        if (original,original+len(base)) not in rom.allocations or rom.read(original,len(base)) != expected:
            return {}
        names = rom.pointer(0x1c3028)
        if decode_text(rom.read(names+13*ABILITY,13)) != '毒满地':
            return {}
        desc = rom.pointer(0x1c3078)+4*ABILITY
        for legacy in (False, True):
            second_at, script_at, text_at = ((LEGACY_SECOND, LEGACY_SCRIPT, LEGACY_TEXT) if legacy
                                             else (SECOND, SCRIPT, TEXT))
            description = LEGACY_DESCRIPTION if legacy else DESCRIPTION
            part2 = second(legacy=legacy)
            spans = ((NEAR,veneer()),(FIRST,first(GBA_BASE+original,bypass,legacy=legacy)),
                     (second_at,part2),(script_at,SCRIPT_BYTES),(text_at,encode_text(description)))
            if (rom.pointer(desc) != text_at or any((at,at+len(data)) not in rom.allocations
                    or rom.read(at,len(data)) != data for at,data in spans)):
                continue
            loc = part2.find(struct.pack('<I',GBA_BASE+script_at))
            if loc < 0 or part2.count(struct.pack('<I',GBA_BASE+script_at)) != 1:
                return {}
            return {NEAR+4:GBA_BASE+FIRST+1, second_at+loc:GBA_BASE+script_at, desc:GBA_BASE+text_at}
        return {}
    except (RomError,ValueError,struct.error,IndexError):
        return {}


def validate(project):
    try:
        from . import spicy_spray
        if project.rom.read(spicy_spray.HOOKS[0], len(spicy_spray.BEFORE[0])) == spicy_spray.BEFORE[0]:
            return []
        original = spicy_original(project)
        base = spicy_spray.code(False,spicy_spray.bypass_address(project))
        if project.rom.read(original,len(base)) == base:
            return []
        if not approved_references(project.rom, project=project):
            raise RomError('Toxic Debris code or referenced resources differ')
        if project.rom.pointer(project.ability_addition.layout['descriptions'] + 4*ABILITY) == LEGACY_TEXT:
            return [{'severity':'warning','message':'Toxic Debris needs its dynamic-category upgrade'}]
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':str(error)}]


def install(project):
    """Install only after the separately audited A7E7 duplicate map is recovered."""
    from . import spicy_spray
    rom = project.rom
    if spicy_spray.validate(project):
        raise RomError('Toxic Debris requires the verified original Spicy Spray implementation')
    original = spicy_original(project)
    bypass = spicy_spray.bypass_address(project)
    old = spicy_spray.code(False,bypass)
    names = project.ability_addition.layout['names']
    desc = project.ability_addition.layout['descriptions'] + ABILITY*4
    if (rom.read(original,len(old)) != old or decode_text(rom.read(names+13*ABILITY,13)) != '毒满地'
            or project.ability_addition.record_width != 'added_ids_u16'):
        raise RomError('Toxic Debris requires its original placeholder and dispatcher')
    spans=((NEAR,veneer()),(FIRST,first(GBA_BASE+original,bypass)),(SECOND,second()),
           (SCRIPT,SCRIPT_BYTES),(TEXT,encode_text(DESCRIPTION)))
    with rom.transaction('Reuse Toxic Spikes for Toxic Debris'):
        for at,data in spans:
            rom.allocate(len(data),4,at=at)
            rom.write(at,data)
        rom.write(original,_bl(GBA_BASE+original,GBA_BASE+NEAR))
        rom.write_pointer(desc,TEXT)
        issues = validate(project)+spicy_spray.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'ability':ABILITY,'veneer':NEAR,'code':[FIRST,SECOND],'script':SCRIPT,'description':TEXT}


def upgrade(project):
    """Replace the earlier static-category prototype without losing undo history."""
    from . import spicy_spray
    rom = project.rom
    original = spicy_original(project)
    bypass = spicy_spray.bypass_address(project)
    old = ((FIRST,first(GBA_BASE+original,bypass,legacy=True)),
           (LEGACY_SECOND,second(legacy=True)),(LEGACY_SCRIPT,SCRIPT_BYTES),
           (LEGACY_TEXT,encode_text(LEGACY_DESCRIPTION)))
    if (not approved_references(rom) or any((a,a+len(b)) not in rom.allocations or rom.read(a,len(b)) != b for a,b in old)):
        raise RomError('Expected the intact static-category Toxic Debris prototype')
    spans = ((FIRST,first(GBA_BASE+original,bypass)),(SECOND,second()),
             (SCRIPT,SCRIPT_BYTES),(TEXT,encode_text(DESCRIPTION)))
    with rom.transaction('Use native dynamic move category for Toxic Debris'):
        for at,data in old:
            rom.release(at,at+len(data))
        for at,data in spans:
            rom.allocate(len(data),4,at=at)
            rom.write(at,data)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + ABILITY*4,TEXT)
        issues = validate(project)+spicy_spray.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'ability':ABILITY,'code':[FIRST,SECOND],'script':SCRIPT,'description':TEXT}
