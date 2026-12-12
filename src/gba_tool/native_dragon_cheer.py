"""Dragon Cheer shares Focus Energy's crit state, cleanup and native messages.

The otherwise unused status2 bit 7 distinguishes a one-stage boost from native
Focus Energy's two stages. Bit 20 remains set in both cases, retaining the
engine's existing Focus Energy/Lansat exclusion. Ordinary switch clearing owns
the whole word; Baton Pass and Costar explicitly transfer both bits.
"""
import hashlib
import struct

from . import gen9, native_stat_abilities
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE, TEMPLATE = 1000, 116
EFFECT, COMMAND, CRITICAL, COSTAR, BATON = 0x1D04638, 0x1D77388, 0x1D5DCB0, 0x1D48474, 0x3A40C
HOOKS = (EFFECT, COMMAND, CRITICAL, COSTAR, BATON)
BEFORE = tuple(bytes.fromhex(s) for s in (
    'a157d009', '01200508', '0192e4064c4ae40f', 'ba009b187f229978', '07001015'))
NUMERIC_ROW = bytes.fromhex('000010000f00000032000209')
ROW = bytes.fromhex('3c0010000f00100000000209')
TEMPLATE_ROW = bytes.fromhex('3c0000001e00100008000209')
DESCRIPTION = '鼓舞同伴，要害等级提高一级，龙属性同伴提高两级。'
FOCUS, ONE_STAGE = 0x00100000, 0x80
DEPENDENCIES = (
    (0x52000, 0x5205C, '4d5f63c755591e382fad24792140720610b8091e38f1e2189c2ee98405e6b99e'),
    (0x3A284, 0x3A734, '7490511db71182b860a1740edb836c1853a4148e0ab910fc4dd082479e6f31b0'),
    (0x3A75C, 0x3A7B4, '9acadb9525bd4b301fe246767e27041148bb420612fef24a6a6deeda245e1f20'),
    (0x54134, 0x5417C, 'fed47fa1685fbf40c2c3e30dc084b8a565062793981d71a0527e01b8d07ebf13'),
    (0x1D48470, 0x1D48484, '11acd905df290c7f359d48b835d7c492a3ec48fbfad407a3e58389832c6c03b7'),
    (0x1D5DCA4, 0x1D5DCD6, 'a705084d97e91cc6a88275b0b91498abbc120a112af946dd5717e21a07b277ca'),
    (0x1D5B0A4, 0x1D5B0D8, '7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x1D4B194, 0x1D4B1DC, 'e1877b1ed3a520f456c72f6bd848cf28540059b5468ed7fa50cb8d1c59e830e9'),
)


def command():
    return _assemble([
        ('ldr', 0, 0x020241EA), ('h', 0x8800), ('ldr', 1, MOVE),
        ('h', 0x4288), ('b', 0, 'cheer'),
        ('ldr', 3, 0x08052001), ('h', 0x4718),
        ('label', 'cheer'), ('h', 0xB530), ('ldr', 5, 0x02024214),
        ('h', 0x6828, 0x7840, 0x2802), ('b', 2, 'message'),
        ('ldr', 0, 0x02022FEC), ('h', 0x6800, 0x2101, 0x4208), ('b', 0, 'fail'),
        ('ldr', 0, 0x0202420B), ('h', 0x7804, 0x2002, 0x4044, 0x0020),
        *_call(0x09D5B0A4), ('h', 0x2800), ('b', 0, 'fail'),
        ('h', 0x6828, 0x7840, 0x2800), ('b', 1, 'apply'),
        # Only one native partner exists. Select it before attack cancellation
        # so Soundproof is checked on the receiver, rather than the user.
        ('ldr', 0, 0x0202420C), ('h', 0x7004), ('b', 14, 'advance'),
        ('label', 'apply'), ('h', 0x2058, 0x4360), ('ldr', 1, 0x02024084),
        ('h', 0x1840, 0x0004, 0x3450, 0x6820), ('ldr', 1, FOCUS),
        ('h', 0x4208), ('b', 1, 'fail'), ('h', 0x4308, 0xB401),
        # HasType owns both BattlePokemon types and the native third type in
        # BattleStruct+48*battler+7; BattlePokemon+0x23 is not a type slot.
        ('ldr', 0, 0x0202420B), ('h', 0x7800, 0x2102, 0x4048, 0x2110),
        *_call(0x09D4B194), ('h', 0x2800, 0xBC01), ('b', 1, 'dragon'),
        ('h', 0x2180, 0x4308), ('b', 14, 'store'),
        ('label', 'dragon'), ('h', 0x2180, 0x4388),
        ('label', 'store'), ('h', 0x6020), ('ldr', 0, 0x02024337),
        ('h', 0x2100, 0x7001), ('b', 14, 'advance'),
        ('label', 'message'),
        # Borrow the native getting-pumped text with its correct battler name.
        # Swap only after attack animation, and undo before native MoveEnd.
        ('ldr', 0, 0x0202420B), ('h', 0x7801, 0x2202, 0x4051, 0x7001),
        ('label', 'advance'), ('h', 0x6828, 0x3002, 0x6028, 0xBD30),
        ('label', 'fail'), ('ldr', 0, 0x082D9F1A), ('h', 0x6028, 0xBD30),
        ('label', 'call'), ('h', 0x4718),
    ])


def critical():
    return _assemble([
        ('h', 0xB401, 0x788C, 0x06E4, 0x0FE4, 0x0064, 0x7808, 0x0600),
        ('b', 5, 'done'), ('h', 0x2C00), ('b', 0, 'done'), ('h', 0x3C01),
        ('label', 'done'), ('h', 0xBC01, 0x9201), ('ldr', 2, 0x2D2),
        *_jump(0x09D5DCBA),
    ])


def costar():
    return _assemble([
        ('h', 0xB40F, 0x00B8), ('ldr', 1, 0x020242AC),
        ('h', 0x1840, 0x7880, 0x0600), ('b', 5, 'done'),
        ('h', 0x0038, 0x2100), *_call(0x09D45ABC), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x0078), ('ldr', 1, 0x0203F000), ('h', 0x5A08),
        ('ldr', 1, native_stat_abilities.COSTAR), ('h', 0x4288), ('b', 1, 'done'),
        ('h', 0x2002, 0x4078), *_call(0x09D5B0A4), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x2002, 0x4078, 0x2158, 0x4348, 0x4379),
        ('ldr', 2, 0x020240D4), ('h', 0x1880, 0x1889, 0x7800, 0x2280, 0x4010,
                                    0x780B, 0x4393, 0x4303, 0x700B),
        ('label', 'done'), ('h', 0xBC0F, 0x00BA, 0x189B, 0x227F, 0x7899),
        *_jump(0x09D4847C),
        ('label', 'call'), ('h', 0x4718),
    ])


def script(base):
    body = base + 17
    return (struct.pack('<BBIHI', 0x2A, 0, 0x020241EA, MOVE, body)
            + b'\x28'+struct.pack('<I', 0x09D057A1)
            + bytes.fromhex('9a00009a010203090a9a0213d0c85c081240009a03284e8a2d08'))


def parts(base=GBA_BASE):
    codes = (command(), critical(), costar())
    offsets = (0, len(codes[0]), len(codes[0])+len(codes[1]), sum(map(len, codes)))
    data = b''.join(codes)+script(base+offsets[3])
    return data+encode_text(DESCRIPTION), (*offsets, len(data))


def hook(target, register=3):
    return struct.pack('<HHI', 0x4800 | register << 8, 0x4700 | register << 3,
                       GBA_BASE+target+1)


def _dependencies(rom):
    for start, end, digest in DEPENDENCIES:
        data = bytearray(rom.read(start, end-start))
        for at, old in zip(HOOKS, BEFORE):
            if start <= at and at+len(old) <= end:
                data[at-start:at-start+len(old)] = old
        if start <= 0x3A3F0 < end:
            if rom.pointer(0x3A3F0) != rom.pointer(0x1CC):
                raise RomError('Dragon Cheer switch-in move-table reference differs')
            data[0x3A3F0-start:0x3A3F4-start] = rom.source[0x3A3F0:0x3A3F4]
        if (hashlib.sha256(rom.source[start:end]).hexdigest() != digest
                or hashlib.sha256(data).hexdigest() != digest):
            raise RomError('Dragon Cheer native state dependency differs')
    stat_at = struct.unpack_from('<I', rom.read(native_stat_abilities.HOOKS[0], 8), 4)[0]-GBA_BASE-1
    stat_code, stat_offsets = native_stat_abilities._parts(GBA_BASE+stat_at)
    if ((stat_at, stat_at+len(stat_code)) not in rom.allocations
            or rom.read(stat_at, len(stat_code)) != stat_code
            or any(rom.read(at, 8) != native_stat_abilities.hook(stat_at+off)
                   for at, off in zip(native_stat_abilities.HOOKS, stat_offsets))):
        raise RomError('Dragon Cheer requires the complete installed Costar implementation')
    # The source Psych Up copies only eight stat stages; no Focus Energy bit.
    # This deliberately preserves that pre-existing native rule.
    if rom.read(0x1D77414, 4) != bytes.fromhex('35410508'):
        raise RomError('Dragon Cheer native Psych Up command differs')
    if rom.read(0x3AB20, 4) != bytes.fromhex('84400202') or rom.read(0x3AB38, 4) != bytes.fromhex('64400202'):
        raise RomError('Dragon Cheer native faint-clear state roots differ')
    if (rom.read(0x1D5DDE4, 8) != bytes.fromhex('84400202d2020000')
            or rom.read(0x1D485B8, 4) != bytes.fromhex('ac420202')):
        raise RomError('Dragon Cheer native crit/entry literal roots differ')
    pointers = (0x1D469C0, 0x1D4EF5C, 0x1D4F2CC, 0x1D5B894, 0x1D5F364,
                0x1D5F5C4, 0x1D6A33C, 0x1D6D3C8, 0x1D71A28, 0x1D893CC)
    table = rom.pointer(pointers[0])
    if any(rom.pointer(p) != table for p in pointers):
        raise RomError('Dragon Cheer sound-list references differ')
    end = next((b for a, b in rom.allocations if a == table), None)
    if end is None or MOVE not in struct.unpack('<'+str((end-table)//2)+'H', rom.read(table, end-table)):
        raise RomError('Dragon Cheer requires its native sound membership')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[a:a+len(b)] for a, b in zip(HOOKS, BEFORE)) != BEFORE
            or rom.source[STATS+TEMPLATE*12:STATS+(TEMPLATE+1)*12] != TEMPLATE_ROW):
        raise RomError('Dragon Cheer requires the verified Focus Energy engine')
    for at, before in zip(HOOKS, BEFORE):
        if not rom._writable(at, at+len(before)):
            rom.authorize(at, at+len(before), 'UE55 Dragon Cheer native crit and state paths')


def _installed(rom):
    base = rom.pointer(COMMAND)-1
    payload, offsets = parts(GBA_BASE+base)
    expected = (struct.pack('<I', GBA_BASE+base+offsets[3]),
                struct.pack('<I', GBA_BASE+base+1), hook(base+offsets[1], 4),
                hook(base+offsets[2], 2), struct.pack('<I', 0x15100087))
    if ((base, base+len(payload)) not in rom.allocations or rom.read(base, len(payload)) != payload
            or tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) != expected
            or rom.pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4) != base+offsets[4]):
        raise RomError('Dragon Cheer complete runtime or transfer paths differ')
    _dependencies(rom)
    return base


def recognize(rom, ident, row, animation):
    if ident != MOVE or row != ROW or animation != rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]:
        return False
    try:
        _installed(rom)
        return True
    except (RomError, ValueError, struct.error):
        return False


def valid_description(rom, ident, row, start, end):
    if not recognize(rom, ident, row, rom.read(ANIMATIONS+ident*4, 4)):
        return False
    base = _installed(rom)
    return start == base+parts()[1][4] and end == start+len(encode_text(DESCRIPTION))


def validate(project):
    try:
        rom, manager = project.rom, project.move_addition
        if tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) == BEFORE:
            if manager.active and manager.layout['count'] > MOVE and rom.read(manager.offset('stats')+MOVE*12, 12) == ROW:
                raise RomError('Dragon Cheer row exists without its state hooks')
            return []
        if (manager.layout['count'] <= MOVE
                or not recognize(rom, MOVE, rom.read(manager.offset('stats')+MOVE*12, 12), rom.read(ANIMATIONS+MOVE*4, 4))):
            raise RomError('Dragon Cheer move, animation or runtime differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Dragon Cheer: '+str(error)}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'dragon_cheer')
    row_at, desc = manager.offset('stats')+MOVE*12, manager.offset('descriptions')+(MOVE-1)*4
    baseline = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0]-GBA_BASE
    authorize(rom)
    _dependencies(rom)
    if (source['fields'] != {'power': 0, 'accuracy': 0, 'pp': 15, 'priority': 0}
            or source['target'] != 'TARGET_ALLY' or source['reference_effect'] != 'EFFECT_DRAGON_CHEER'
            or source['type_name'] != 'DRAGON' or source['category_name'] != 'STATUS'
            or project.adapter.get_record('moves', MOVE)['name'] != '龙声鼓舞'
            or rom.read(row_at, 12) != NUMERIC_ROW or rom.pointer(desc) != baseline
            or tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) != BEFORE
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Dragon Cheer requires its untouched numeric slot')
    with rom.transaction('Reuse native Focus Energy for Dragon Cheer one/two-stage boosts'):
        data, _ = parts()
        at = _allocate_best(rom, len(data), 0, len(rom.data))
        data, offsets = parts(GBA_BASE+at)
        rom.write(at, data)
        rom.write_pointer(EFFECT, at+offsets[3])
        rom.write_pointer(COMMAND, at+1)
        rom.write(CRITICAL, hook(at+offsets[1], 4))
        rom.write(COSTAR, hook(at+offsets[2], 2))
        rom.write(BATON, struct.pack('<I', 0x15100087))
        rom.write(row_at, ROW)
        rom.write(ANIMATIONS+MOVE*4, rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        rom.write_pointer(desc, at+offsets[4])
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'payload': at, 'bytes': len(data), 'extra_ram': 0,
            'crit_stages': {'non_dragon': 1, 'dragon': 2},
            'limitations': ['borrowed Focus Energy animation and text',
                            'native Psych Up retains its existing stage-only copying rule',
                            'complete natural battle and hardware not tested']}
