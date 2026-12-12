"""Champions Salt Cure uses native secondary gates and passive HP scripts.

Rules: rh-hideout/pokeemerald-expansion@201cbf9668b92cf66eabff8ba31aeef5314f6a1a.
src/battle_end_turn.c SHA256
778d7f53e39eccb885b838b74137f902154c20b0744ad76eed9b7e2320423dcb.
test/battle/move_effect_secondary/salt_cure.c SHA256
b8f796dc51e6304225bf423c07716df89f6496f157e517b384c35cc021fa83f1.
The selected Champions rules deal maxHP/8 to Water/Steel, maxHP/16 otherwise.
Four volatile bits use the existing tail halfword at 12E, bits 12..15. No
trapping flags or timers are set. All other twelve bits remain untouched.
"""
import hashlib
import struct

from . import battle_party_tail as tail
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE = 951
NAME = '盐腌'
TEMPLATE = 52
NUMERIC = bytes.fromhex('002805640f00000032000009')
ROW = bytes.fromhex('122805640f64000032080009')
DESCRIPTION = '盐腌每回合扣最大HP的1/16，水或钢属性扣1/8，换下解除。'
SECONDARY, DISPATCH, ADVANCE, SWITCH = 0x1D5A46E, 0x1D4C18E, 0x1D4D252, 0x4C954
HOOKS = (SECONDARY, DISPATCH, ADVANCE, SWITCH)
BEFORE = tuple(bytes.fromhex(s) for s in (
    '08210b420cd08b431380', '03980078262801d901f0d0f8',
    '039b1b78039a01331370', '584c574e30785827'))
RESIDUAL_SCRIPT = 0x082DB315
DEPENDENCIES = (
    (0x1D4C130, 0x1D4C19E, '5c5f2d395a0af87dca425048f4488ccd603b27aa3705c1302cb25cc8615d0642'),
    (0x1D4C19E, 0x1D4C1EC, '82c143309fc611d2dbd9f258141d142cf7f6a69cdc29d476d693eb35eb4191f1'),
    (0x1D4C550, 0x1D4C5EA, 'b666c6fdc8da700cbecb401f291e786134c2a6cc732957d09c01e3fe5e537f35'),
    (0x1D4D252, 0x1D4D25C, 'a19b58b828e18168d8b2c20e263eb41f618c07cfa4a402165b2cedbd6c9698c6'),
    (0x1D4D270, 0x1D4D288, '16d0bf56a3a5aa650abd3cdbbb1172d2fb04c5e0c12391d411720aa5b26018ce'),
    (0x1D4C990, 0x1D4C99A, 'afad0846ac2f440a44ec211ef1ffc8e61c28d8c932f6ae2378c290ce9f7d8d49'),
    (0x1D4B088, 0x1D4B0A4, 'a87c69e4f089f6a0e66c556e7c79f535c2bc71761d8acfa028a67523ff36fff7'),
    (0x1D4B194, 0x1D4B1D4, '64193e1d2b1c067a14a414543bfc399aacbb378f0641e205831d3b5b4541c8b1'),
    (0x1D5A380, 0x1D5A414, 'f1fbca78a12a9d59282d47db5be7bebb8165a65cbee06af42bebeee0faa51159'),
    (0x1D5A46E, 0x1D5A48E, '9127b5a60d9df1b95a8b79607deaa962882efed09feed2057ad9459995abcd22'),
    (0x1D5A616, 0x1D5A638, '9452ea9eb1119dc507af6299f3dd704637238aed6c23c86750d5daf182fc5677'),
    (0x1D61904, 0x1D6193C, '9ee969662cc0227fc128b8072999a5c0106862ee40968f001eef0270fe708db2'),
    (0x1D5B0A4, 0x1D5B0D8, '7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x1D55A04, 0x1D55A12, '47dbb650956482b525d0254e77695982eb374c5a9f9cb8142f0d011eab527913'),
    (0x1D497B8, 0x1D497BC, '8306d4d350fc48a6d1e17566ca2ce2eb6d2305ae74ac2312f569ab159602e167'),
    (0x1D45ABC, 0x1D45B54, 'e1f2a8b0a33bb2acd80b7709f75219742d37947bfce44497246bda8ce6d54cdd'),
    (0x4C93C, 0x4C954, '5c9bfb23b7e50cd87952924db1eaf931e77ff4030819ac827ccee641321db18e'),
    (0x4C954, 0x4C974, '40778f020fc4d4f13111ec58a93bd1682229ee06757168e57983429356fda04d'),
    (0x4CAAC, 0x4CABC, '0ff4719ffb38331a23ede69ef3445b947818a9a152534e0cf79b89952081a6f7'),
    (0x2DB315, 0x2DB320, '6b4323c01f5f5856102234c4ce8f640c356b6b8483e87b8291b1dc9e9c19a1c9'),
    (0x2DB245, 0x2DB25F, '0d4bb9b882b75e4de6e7ae1e3ce56588d77d7c06a34291bc21a00066cbd735b8'),
)
SALT_PHASE, WRAP_PHASE = 39, 13


def mutate():
    # r0 battler, r1 0=clear/1=set. Only its assigned high bit is touched.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'done'), ('ldr', 3, tail.BATTLE_POINTER),
        ('h', 0x681B, 0x2B00), ('b', 0, 'done'),
        ('ldr', 2, tail.PADDING), ('h', 0x189B), ('ldr', 2, 0x1000),
        ('h', 0x4082, 0x8818, 0x2900), ('b', 0, 'clear'),
        ('h', 0x4310), ('b', 14, 'store'), ('label', 'clear'), ('h', 0x4390),
        ('label', 'store'), ('h', 0x8018), ('label', 'done'), ('h', 0x4770),
    ])


def secondary(mutate_at):
    return _assemble([
        # The absolute hook used r3; recover the native pending flags first.
        ('h', 0x8813, 0xB40F), ('ldr', 0, 0x020241EA), ('h', 0x8800),
        ('ldr', 1, MOVE), ('h', 0x4288), ('b', 1, 'old'),
        ('h', 0x2108, 0x420B), ('b', 0, 'old'), ('h', 0x438B, 0x8013),
        ('h', 0x2D00), ('b', 1, 'done'), ('h', 0x0020, 0x2101), *_call(mutate_at),
        ('label', 'done'), ('h', 0xBC0F), *_jump(0x09D5A616),
        ('label', 'old'), ('h', 0xBC0F, 0x2108, 0x420B), ('b', 0, 'next'),
        ('h', 0x438B, 0x8013), *_jump(0x09D5A478),
        ('label', 'next'), *_jump(0x09D5A48E), ('label', 'call'), ('h', 0x4718),
    ])


def dispatch():
    return _assemble([
        ('h', 0x9803, 0x7800, 0x2827), ('b', 0, 'salt'),
        ('h', 0x2826), ('b', 9, 'old'), *_jump(0x09D4D33A),
        ('label', 'old'), *_jump(0x09D4C19A),
        ('label', 'salt'),
        # Consume the synthetic stage before running any script. The next
        # invocation resumes the untouched native stage immediately after Wrap.
        ('h', 0x9B03, 0x200E, 0x7018, 0x2F00), ('b', 0, 'none'),
        ('ldr', 2, tail.PADDING), ('h', 0x1952, 0x8810), ('ldr', 1, 0x1000),
        ('h', 0x40A1, 0x4208), ('b', 0, 'none'),
        ('h', 0x0020), *_call(0x09D55A04), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0020, 0x2108), *_call(0x09D4B194), ('h', 0x2800), ('b', 1, 'strong'),
        ('h', 0x0020, 0x210B), *_call(0x09D4B194), ('h', 0x2800), ('b', 1, 'strong'),
        ('h', 0x2204), ('b', 14, 'damage'), ('label', 'strong'), ('h', 0x2203),
        ('label', 'damage'), ('h', 0x2058, 0x4360, 0x1980, 0x8D80, 0x40D0),
        ('b', 1, 'store'), ('h', 0x2001), ('label', 'store'),
        ('ldr', 1, 0x020241F0), ('h', 0x6008), ('ldr', 0, MOVE), *_call(0x09D4C114),
        ('ldr', 0, RESIDUAL_SCRIPT), *_call(0x09D4B088), ('h', 0x2001),
        *_jump(0x09D4D270), ('label', 'none'), ('h', 0x2000), *_jump(0x09D4D270),
        ('label', 'call'), ('h', 0x4718),
    ])


def advance():
    return _assemble([
        ('h', 0x9B03, 0x781B, 0x9A03, 0x2B0D), ('b', 0, 'salt'),
        ('h', 0x3301, 0x7013), *_jump(0x09D4D25C),
        ('label', 'salt'), ('h', 0x2327, 0x7013), *_jump(0x09D4D270),
    ])


def switch(mutate_at):
    return _assemble([
        ('h', 0xB40F, 0x7820, 0x2100), *_call(mutate_at), ('h', 0xBC0F),
        ('ldr', 4, 0x02024084), ('ldr', 6, 0x02024064), ('h', 0x7830, 0x2758),
        *_jump(0x0804C95C), ('label', 'call'), ('h', 0x4718),
    ])


def parts(base=GBA_BASE):
    codes = [mutate()]
    offsets = []
    for factory, args in ((secondary, (base,)), (dispatch, ()), (advance, ()), (switch, (base,))):
        offsets.append(sum(map(len, codes)))
        codes.append(factory(*args))
    code = b''.join(codes)
    return code+encode_text(DESCRIPTION), offsets, len(code)


def hook(index, at):
    site, before = HOOKS[index], BEFORE[index]
    if site & 2:
        result = bytes.fromhex('014b1847c046')+struct.pack('<I', GBA_BASE+at+1)
    else:
        reg = 3
        result = struct.pack('<HHI', 0x4800+(reg<<8), 0x4700+(reg<<3), GBA_BASE+at+1)
    return result+bytes.fromhex('c046')*((len(before)-len(result))//2)


def dispatch_hook_preserving_stride(at):
    """Use the displaced r0, preserving the native r3 BattleMon stride."""
    old = hook(1, at)
    if old[:6] != bytes.fromhex('014b1847c046'):
        raise RomError('Salt Cure dispatch hook format differs')
    return bytes.fromhex('01480047c046') + old[6:]


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Salt Cure source fingerprint differs')
    for start, end, digest in DEPENDENCIES:
        current = bytearray(rom.read(start, end-start))
        for at, before in zip(HOOKS, BEFORE):
            if start <= at and at+len(before) <= end:
                current[at-start:at-start+len(before)] = before
        if start == 0x1D61904 and current[:8] != rom.source[start:start+8]:
            from . import covert_cloak
            if not covert_cloak.recognized(rom,covert_cloak.ITEM):
                raise RomError('Salt Cure secondary protection helper is not a complete approved owner')
            current[:8] = rom.source[start:start+8]
        if start == SWITCH:
            from . import native_paradox_abilities as paradox
            offset = paradox.SWITCH-start
            before = paradox.BEFORE[-1]
            if current[offset:offset+len(before)] != before:
                if not paradox.approved_native_dependency(rom):
                    raise RomError('Salt Cure requires the complete Paradox switch owner')
                current[offset:offset+len(before)] = before
        if (hashlib.sha256(rom.source[start:end]).hexdigest() != digest
                or hashlib.sha256(current).hexdigest() != digest):
            raise RomError('Salt Cure native dependency differs at '+hex(start))


def authorize(rom):
    _dependencies(rom)
    if tuple(rom.source[a:a+len(b)] for a, b in zip(HOOKS, BEFORE)) != BEFORE:
        raise RomError('Salt Cure original hook instructions differ')
    for at, before in zip(HOOKS, BEFORE):
        if not rom._writable(at, at+len(before)):
            rom.authorize(at, at+len(before), 'Native Salt Cure secondary, residual and switch paths')


def _runtime(rom):
    target = rom.pointer(SECONDARY+6)-1
    at = next((a for a,b in rom.allocations if a <= target < b), None)
    if at is None:
        raise RomError('Salt Cure complete owned runtime is missing')
    payload, offsets, text_off = parts(GBA_BASE+at)
    hooks = [rom.read(site,len(old)) for site,old in zip(HOOKS,BEFORE)]
    expected = [hook(i,at+off) for i,off in enumerate(offsets)]
    fixed = expected.copy()
    fixed[1] = dispatch_hook_preserving_stride(at+offsets[1])
    if ((at, at+len(payload)) not in rom.allocations or rom.read(at,len(payload)) != payload
            or hooks not in (expected, fixed)):
        raise RomError('Salt Cure complete owned payload or hooks differ')
    _dependencies(rom)
    if not tail.approved_extension(rom):
        raise RomError('Salt Cure requires the complete owned native battle tail')
    return at,text_off


def approved_native_dependency(rom):
    if all(rom.read(a,len(b)) == b for a,b in zip(HOOKS,BEFORE)):
        return False
    at,text_off = _runtime(rom)
    stats,names,descriptions = rom.pointer(0x4E9F0),rom.pointer(0x148),rom.pointer(0x1C3EFC)
    if (rom.read(stats+MOVE*12,12) != ROW or decode_text(rom.read(names+MOVE*13,13)) != NAME
            or rom.read(ANIMATIONS+MOVE*4,4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(descriptions+(MOVE-1)*4) != at+text_off):
        raise RomError('Salt Cure name, numeric row, animation or owned description differs')
    from .native_move_traits import NativeMoveTraits
    if MOVE not in NativeMoveTraits(rom).layout['sheer_force']['members']:
        raise RomError('Salt Cure complete native Sheer Force membership is missing')
    return True


def approved_references(rom):
    if not approved_native_dependency(rom):
        return {}
    at,text_off = _runtime(rom)
    _,offsets,_ = parts(GBA_BASE+at)
    refs = {site+(6 if site&2 else 4):GBA_BASE+at+off+1 for site,off in zip(HOOKS,offsets)}
    refs[rom.pointer(0x1C3EFC)+(MOVE-1)*4] = GBA_BASE+at+text_off
    return refs


def native_dependency_hooks(rom):
    """Exact source normalization only after the complete feature is proven."""
    return dict(zip(HOOKS,BEFORE)) if approved_native_dependency(rom) else {}


def recognize(rom, ident, row, animation, descriptions=None):
    try:
        return (ident == MOVE and row == ROW and approved_native_dependency(rom)
                and animation == rom.source[ANIMATIONS+4:ANIMATIONS+8]
                and (descriptions is None or descriptions == rom.pointer(0x1C3EFC)))
    except (RomError,ValueError,struct.error):
        return False


def valid_description(rom, ident, row, start, end):
    if not recognize(rom,ident,row,rom.read(ANIMATIONS+ident*4,4)):
        return False
    at,text_off = _runtime(rom)
    return start == at+text_off and end == start+len(encode_text(DESCRIPTION))


def validate(project):
    try:
        if not approved_native_dependency(project.rom):
            return []
        if MOVE not in project.native_move_traits.layout['sheer_force']['members']:
            raise RomError('Salt Cure native Sheer Force membership is missing')
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Salt Cure: '+str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(a,len(b)) != b for a,b in zip(HOOKS,BEFORE)):
        raise RomError('Salt Cure hooks have already changed')
    if not tail.approved_extension(rom):
        raise RomError('Salt Cure requires the complete installed battle tail')
    stats,descriptions = rom.pointer(0x4E9F0),rom.pointer(0x1C3EFC)
    if (project.adapter.get_record('moves',MOVE)['name'] != NAME
            or rom.read(stats+MOVE*12,12) != NUMERIC
            or rom.read(ANIMATIONS+MOVE*4,4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Salt Cure requires the exact numeric move slot')
    with rom.transaction('Use native secondary and residual paths for Champions Salt Cure'):
        project.native_move_traits.extend({'sheer_force':[MOVE]})
        payload,_,_ = parts()
        at = _allocate_best(rom,len(payload),0,len(rom.data))
        payload,offsets,text_off = parts(GBA_BASE+at)
        rom.write(at,payload)
        for i,(site,off) in enumerate(zip(HOOKS,offsets)):
            rom.write(site,hook(i,at+off))
        rom.write(stats+MOVE*12,ROW)
        rom.write_pointer(descriptions+(MOVE-1)*4,at+text_off)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move':MOVE,'code':at,'bytes':len(payload),'runtime_bytes':text_off,
            'heap_bytes':0,'marker_offset':tail.PADDING,'mask':0xF000,'ruleset':'GEN_CHAMPIONS',
            'limitations':['default animation','no separate initial Salt Cure popup']}


def repair_dispatch(project):
    """Repair the complete legacy install in place; do not alter old replay."""
    rom = project.rom
    if not approved_native_dependency(rom):
        raise RomError('Salt Cure dispatch repair requires the complete installed feature')
    at, _ = _runtime(rom)
    _, offsets, _ = parts(GBA_BASE+at)
    old = hook(1,at+offsets[1])
    fixed = dispatch_hook_preserving_stride(at+offsets[1])
    if rom.read(DISPATCH,len(old)) != old:
        raise RomError('Salt Cure dispatch repair requires the exact legacy hook')
    with rom.transaction('Preserve the native battler stride during Salt Cure dispatch'):
        rom.write(DISPATCH,fixed)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'hook': DISPATCH, 'changed_bytes': 2, 'new_allocations': 0}
