"""Tidy Up shares Dragon Dance's stat commands and native Substitute fading.

The extra command clears only entry hazards and Substitute. It preserves side
screens, terrain, trapping and Leech Seed. No additional battle RAM is needed.
"""
import hashlib
import struct

from . import champions_stalwart, gen9
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

MOVE, TEMPLATE = 969, 349
EFFECT, CHECK, CLEAR = 0x1D04560, 0x1D79EC0, 0x1D79F8C
HOOKS = (EFFECT, CHECK, CLEAR)
BEFORE = tuple(bytes.fromhex(s) for s in ('e35fd009', '7975d609', 'bd4dd609'))
NUMERIC_ROW = bytes.fromhex('000000000a00000032000209')
ROW = bytes.fromhex('060000000a00100008050210')
TEMPLATE_ROW = bytes.fromhex('060010001400100008050210')
DESCRIPTION = '清除双方场地陷阱和所有替身，提高自己的攻击和速度。'
DEPENDENCIES = (
    (0x1D53438, 0x1D53544, '7aaa0cf2b5e94959842f8a9f69174b2f0349c7b9d896ac33201036d68fdc013c'),
    (0x1D64DBC, 0x1D65104, '186e58d7241a983abf1a0f20957defbddc3cc6dfd392f007b015a7d69cc0c0bf'),
    (0x1D67544, 0x1D675C4, '93292d68377feababf8ca4bcf3bc0f960b542921fc149ffaca7796f738dfb116'),
    (0x1D6A2D4, 0x1D6A33C, '0865174d6aeb00be9c8b3751e405b425f70283efa931cf41f240480f6b768749'),
)
FADE = bytes.fromhex('450002000000001081003c')


def probe():
    # Native Rapid Spin/Defog own the masks: Spikes; Toxic Spikes, rocks,
    # Sticky Web; and the native Steelsurge hazard. Ignore unrelated timers.
    return _assemble([
        ('h', 0xB5F0), ('ldr', 4, 0x02024218), ('h', 0x6824, 0x34C0),
        ('ldr', 5, 0x0202428E), ('h', 0x2600),
        ('label', 'side'), ('h', 0x8828, 0x2110, 0x4208), ('b', 1, 'yes'),
        ('h', 0x78A0, 0x212D, 0x4208), ('b', 1, 'yes'),
        ('h', 0x7A20, 0x2108, 0x4208), ('b', 1, 'yes'),
        ('h', 0x3409, 0x3502, 0x3601, 0x2E02), ('b', 3, 'side'),
        ('ldr', 4, 0x020240D7), ('ldr', 5, 0x0202406C), ('h', 0x782D, 0x2600),
        ('label', 'mon'), ('h', 0x42AE), ('b', 2, 'none'),
        ('h', 0x7820, 0x2101, 0x4208), ('b', 1, 'yes'),
        ('h', 0x3458, 0x3601), ('b', 14, 'mon'),
        ('label', 'none'), ('h', 0x2000, 0xBDF0),
        ('label', 'yes'), ('h', 0x2001, 0xBDF0),
    ])


def check_code(probe_at):
    return _assemble([
        ('ldr', 0, 0x020241EA), ('h', 0x8800), ('ldr', 1, MOVE),
        ('h', 0x4288), ('b', 0, 'tidy'),
        ('ldr', 3, 0x09D67579), ('h', 0x4718),
        # Keep native stat masks, affected battler selection and Contrary/Simple.
        ('label', 'tidy'), ('h', 0x2200, 0xB5F8),
        ('ldr', 6, 0x02024218), ('h', 0x6833), ('ldr', 5, 0x02024214),
        ('h', 0x33EA, 0x801A, 0x682B, 0x781F, 0x2440, 0x0038, 0x43A0),
        *_call(0x09D4AFA8), ('h', 0x0039, 0x4021),
        ('ldr', 3, 0x020241EA), ('h', 0x881A), *_call(0x09D67544),
        ('h', 0x6833, 0x33EC, 0x8018, 0x2800), ('b', 1, 'ok'),
        *_call(probe_at), ('h', 0x2800), ('b', 1, 'ok'),
        *_call(0x09D65984), ('h', 0xBDF8),
        ('label', 'ok'), ('h', 0x682B, 0x3305, 0x602B, 0xBDF8),
        ('label', 'call'), ('h', 0x4718),
    ])


def clear_code():
    return _assemble([
        ('ldr', 0, 0x020241EA), ('h', 0x8800), ('ldr', 1, MOVE),
        ('h', 0x4288), ('b', 0, 'tidy'),
        ('ldr', 3, 0x09D64DBD), ('h', 0x4718),
        ('label', 'tidy'), ('h', 0xB5F0),
        ('ldr', 4, 0x02024218), ('h', 0x6824, 0x34C0),
        ('ldr', 5, 0x0202428E), ('h', 0x2600),
        ('label', 'side'), ('h', 0x8828, 0x2110, 0x4388, 0x8028),
        ('ldr', 0, 0x02024294), ('h', 0x210C, 0x4371, 0x1840, 0x2100, 0x7281),
        ('h', 0x78A0, 0x212D, 0x4388, 0x70A0, 0x7A20, 0x2108, 0x4388, 0x7220),
        ('h', 0x3409, 0x3502, 0x3601, 0x2E02), ('b', 3, 'side'),
        ('ldr', 4, 0x020240D7), ('ldr', 5, 0x0202406C), ('h', 0x782D, 0x2600),
        ('label', 'mon'), ('h', 0x42AE), ('b', 2, 'done'),
        ('h', 0x7820, 0x2101, 0x4208), ('b', 0, 'next'),
        ('h', 0x4388, 0x7020),
        ('ldr', 0, 0x020242BC), ('h', 0x211C, 0x4371, 0x1840, 0x2100, 0x7281),
        # Native SubstituteFade uses gBattlerTarget. Re-enter this command after
        # the controller completes, then restore Tidy Up's self target below.
        ('ldr', 0, 0x0202420C), ('h', 0x7006),
        ('ldr', 4, 0x02024214), ('h', 0x6820, 0x3803),
        ('ldr', 1, 0x082DB6FB), *_call(0x09D4B018), ('h', 0xBDF0),
        ('label', 'next'), ('h', 0x3458, 0x3601), ('b', 14, 'mon'),
        ('label', 'done'), ('ldr', 0, 0x0202420B), ('h', 0x7801, 0x7041, 0xBDF0),
        ('label', 'call'), ('h', 0x4718),
    ])


def _parts(base=GBA_BASE):
    first = probe()
    second = check_code(base)
    third = clear_code()
    dispatch = len(first) + len(second) + len(third)
    body = base + dispatch + 17
    script = (struct.pack('<BBIHI', 0x2A, 0, 0x020241EA, MOVE, body)
              + b'\x28' + struct.pack('<I', 0x09D05FE3)
              + bytes.fromhex('00831c00411a9f2d080203090a834f00831d00cc6dd009284e8a2d08'))
    text_offset = dispatch + len(script)
    return first + second + third + script + encode_text(DESCRIPTION), (
        dispatch, len(first), len(first) + len(second), text_offset)


def _dependencies(rom):
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Tidy Up native source dependency differs')
        live = bytearray(rom.read(start, end - start))
        if start <= 0x1D67574 < end:
            if rom.pointer(0x1D67574) != rom.pointer(0x4E9F0):
                raise RomError('Tidy Up native stat table reference differs')
            live[0x1D67574-start:0x1D67578-start] = rom.source[0x1D67574:0x1D67578]
        if start <= champions_stalwart.HOOK < end and rom.read(champions_stalwart.HOOK, 8) != champions_stalwart.BEFORE:
            champions_stalwart.owner(rom)
            at = champions_stalwart.HOOK-start
            live[at:at+8] = champions_stalwart.BEFORE
        if hashlib.sha256(live).hexdigest() != digest:
            raise RomError('Tidy Up native live dependency differs')
    if rom.read(0x2DB6FB, len(FADE)) != FADE:
        raise RomError('Tidy Up native Substitute fading differs')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[a:a+4] for a in HOOKS) != BEFORE
            or rom.source[STATS+TEMPLATE*12:STATS+(TEMPLATE+1)*12] != TEMPLATE_ROW):
        raise RomError('Tidy Up requires verified native stat and field commands')
    for at in HOOKS:
        if not rom._writable(at, at+4):
            rom.authorize(at, at+4, 'UE55 Tidy Up native command dispatch')


def _installed(rom):
    _, offsets = _parts()
    base = rom.pointer(EFFECT) - offsets[0]
    payload, offsets = _parts(GBA_BASE + base)
    if ((base, base+len(payload)) not in rom.allocations
            or rom.read(base, len(payload)) != payload
            or any(rom.pointer(at) != base+off+(index != 0)
                   for index, (at, off) in enumerate(zip(HOOKS, offsets)))
            or rom.pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4) != base+offsets[3]):
        raise RomError('Tidy Up registered payload or pointers differ')
    _dependencies(rom)
    return base


def recognize(rom, ident, row, animation):
    if (ident != MOVE or row != ROW
            or animation != rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]):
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
    _, offsets = _parts()
    return start == base+offsets[3] and end == start+len(encode_text(DESCRIPTION))


def validate(project):
    try:
        rom = project.rom
        raw = tuple(rom.read(a, 4) for a in HOOKS)
        if raw == BEFORE:
            manager = project.move_addition
            if (manager.active and manager.layout['count'] > MOVE
                    and rom.read(manager.offset('stats')+MOVE*12, 12) == ROW):
                raise RomError('Tidy Up move row exists without its native hooks')
            return []
        manager = project.move_addition
        if (not manager.active or manager.layout['count'] <= MOVE
                or not recognize(rom, MOVE, rom.read(manager.offset('stats')+MOVE*12, 12),
                                 rom.read(ANIMATIONS+MOVE*4, 4))):
            raise RomError('move, animation or complete runtime differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Tidy Up: '+str(error)}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(r for r in gen9.load_pack()['moves'] if r['key'] == 'tidy_up')
    row_at, desc = manager.offset('stats')+MOVE*12, manager.offset('descriptions')+(MOVE-1)*4
    baseline_desc = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0] - GBA_BASE
    authorize(rom)
    _dependencies(rom)
    if (source['fields'] != {'power': 0, 'accuracy': 0, 'pp': 10, 'priority': 0}
            or source['type_name'] != 'NORMAL' or source['category_name'] != 'STATUS'
            or source['target'] != 'TARGET_USER' or source['reference_effect'] != 'EFFECT_TIDY_UP'
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '大扫除'
            or rom.read(row_at, 12) != NUMERIC_ROW
            or tuple(rom.read(a, 4) for a in HOOKS) != BEFORE
            or rom.pointer(desc) != baseline_desc
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Tidy Up untouched identity or numeric row differs')
    with rom.transaction('Reuse native field clearing and stat changes for Tidy Up'):
        payload, _ = _parts()
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        payload, offsets = _parts(GBA_BASE+at)
        rom.write(at, payload)
        for index, (hook_at, off) in enumerate(zip(HOOKS, offsets)):
            rom.write_pointer(hook_at, at+off+(index != 0))
        rom.write(row_at, ROW)
        rom.write(ANIMATIONS+MOVE*4, rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        rom.write_pointer(desc, at+offsets[3])
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'payload': at, 'bytes': len(payload), 'extra_ram': 0,
            'limitations': ['borrowed Dragon Dance animation', 'no dedicated hazard-clear message',
                            'complete natural battle and hardware not tested']}
