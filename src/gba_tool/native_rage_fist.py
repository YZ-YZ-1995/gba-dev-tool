"""Rage Fist uses native hit, Transform and leave events with the owned tail.

Rules: rh-hideout/pokeemerald-expansion@201cbf9668b92cf66eabff8ba31aeef5314f6a1a.
test/battle/move_effect/rage_fist.c SHA256
07eeaefe46993cb81f24437abda24cb3f70f13a12ccfcdb112608cc93bcb4142.
Champions clears on leaving. Substitute hits do not count; zero-HP-loss hits
and Disguise/Ice Face do count. Passive damage/healing and status HP costs do
not. Successful Transform copies the target counter. Values saturate at six,
because every higher value has the same 350 base power and Transform result.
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

MOVE = 976
NAME = '愤怒之拳'
ROW = bytes.fromhex('003207640a00000033000009')
DESCRIPTION = '受招式击中次数越多威力越高，离场后清零。'
POWER, DAMAGE, TRANSFORM, SWITCH, FAINT = (0x1D5EFC8, 0x1D54A06, 0x520D8, 0x1D53552, 0x49EDC)
HOOKS = (POWER, DAMAGE, TRANSFORM, SWITCH, FAINT)
BEFORE = tuple(bytes.fromhex(x) for x in (
    '1b4bed18052d00d8', '2a6810002027ff30c37c', '344b1878011c7143',
    '3022236802332360814b', 'f0f73efc04490868'))
DEPENDENCIES = (
    (0x1D54908, 0x1D54CD8, '6fd5dbae36577302d53f90d2943c8a8e5b7b147d9becdbcb0a5735174ef768f5'),
    (POWER, 0x1D5EFD4, 'cb1917b46024dc8d8d71582ec8fe7fd58d92f9b77c3d606d67993d44877d1de2'),
    (0x5205C, 0x52240, 'f935b30899eb46f60d8a6f67bb3e7f6eaf9e3852f64e11ff16dc6dc37f78b49e'),
    (0x1D53544, 0x1D53574, '3ab6420f7a21f4e8b059fe98d69439c19f5ad2d5910164a7332d90a2d1e88802'),
    (0x49E7C, 0x49F04, '13f403748eec715249b0fda7dec34ddec4b44555b6fe8747da0251f80e2584fe'),
    (0x3A75C, 0x3A7B4, '9acadb9525bd4b301fe246767e27041148bb420612fef24a6a6deeda245e1f20'),
    (0xA6A30, 0xA6A44, 'd0d1bfba676ce4e76e136fbf476b0c248eb6dae8402b24a6bea6276325fcd8dd'),
    (0x4C9BC, 0x4C9CE, '171d87f7acd2226e8a8af83b0689fbc4f7832ad897ca500a88249c3dff05cb11'),
    (0x4CACC, 0x4CAD0, 'b403009780f66d2e16c013fef10c2e686dffb39260b0e5e8e9a2e620bdd1519b'),
)


def slot():
    # Native party index is u16[4]; identity&1 selects the actual party side.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'bad'), ('ldr', 1, 0x0202406E),
        ('h', 0x0042, 0x5A89, 0x2905), ('b', 8, 'bad'),
        ('ldr', 2, 0x02024076), ('h', 0x5C10, 0x2201, 0x4010, 0x2206,
                                        0x4350, 0x1840),
        ('ldr', 1, tail.BATTLE_POINTER), ('h', 0x6809, 0x2900), ('b', 0, 'bad'),
        ('ldr', 2, tail.HITS), ('h', 0x1880, 0x1808, 0x4770),
        ('label', 'bad'), ('h', 0x2000, 0x4770),
    ])


def count(slot_at):
    return _assemble([
        ('h', 0xB500, 0x2E01), ('b', 8, 'done'),
        # Several old recoil scripts omit PASSIVE_HP_UPDATE. Their HP recipient
        # is the attacker, while the actual attack's target remains distinct.
        ('ldr', 1, 0x0202420C), ('h', 0x7809, 0x428C), ('b', 1, 'done'),
        ('ldr', 1, 0x02024280), ('h', 0x6809), ('ldr', 2, 0x00100000),
        ('h', 0x4211), ('b', 1, 'done'),
        ('ldr', 1, 0x020241F0), ('h', 0x6809, 0x2900), ('b', 11, 'done'),
        ('h', 0x0020), *_call(slot_at), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x7801, 0x2906), ('b', 2, 'done'), ('h', 0x3101, 0x7001),
        ('label', 'done'), ('h', 0xBD00), ('label', 'call'), ('h', 0x4718),
    ])


def copy(slot_at):
    return _assemble([
        ('h', 0xB510), ('ldr', 0, 0x0202420C), ('h', 0x7800), *_call(slot_at),
        ('h', 0x0004, 0x2800), ('b', 0, 'done'),
        ('ldr', 0, 0x0202420B), ('h', 0x7800), *_call(slot_at),
        ('h', 0x2800), ('b', 0, 'done'), ('h', 0x7821, 0x7001),
        ('label', 'done'), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def clear(slot_at):
    return _assemble([
        ('h', 0xB500), *_call(slot_at), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x2100, 0x7001), ('label', 'done'), ('h', 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def entry(index, slot_at, count_at, copy_at, clear_at):
    if index == 0:
        return _assemble([
            ('h', 0xB40F), ('ldr', 0, MOVE), ('h', 0x4285), ('b', 1, 'old'),
            ('h', 0x0038), *_call(slot_at), ('h', 0x2400, 0x2800), ('b', 0, 'power'),
            ('h', 0x7804, 0x2C06), ('b', 9, 'power'), ('h', 0x2406),
            ('label', 'power'), ('h', 0x2032, 0x4344, 0x3432, 0xBC0F), *_jump(0x09D5EFD2),
            ('label', 'old'), ('h', 0xBC0F), ('ldr', 3, 0xFFFFFC9C),
            ('h', 0x18ED, 0x2D05), ('b', 8, 'done'), ('h', 0x24A0),
            ('label', 'done'), *_jump(0x09D5EFD2),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 1:
        return _assemble([
            ('h', 0xB40F), *_call(count_at), ('h', 0xBC0F, 0x682A, 0x0010,
                                                            0x2720, 0x30FF, 0x7CC3),
            *_jump(0x09D54A10), ('label', 'call'), ('h', 0x4718),
        ])
    if index == 2:
        return _assemble([
            ('h', 0xB40F), *_call(copy_at), ('h', 0xBC0F),
            ('ldr', 3, 0x0202420B), ('h', 0x7818, 0x1C01, 0x4371),
            *_jump(0x080520E0), ('label', 'call'), ('h', 0x4718),
        ])
    if index == 3:
        return _assemble([
            ('h', 0xB40F), *_call(clear_at), ('h', 0xBC0F, 0x2230, 0x6823,
                                                            0x3302, 0x6023),
            ('ldr', 3, tail.BATTLE_POINTER), *_jump(0x09D5355C),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 4:
        return _assemble([
            ('h', 0xB40F, 0x7820), *_call(clear_at), ('h', 0xBC0F),
            *_call(0x0803A75C), ('ldr', 1, 0x02024214), ('h', 0x6808),
            *_jump(0x08049EE4), ('label', 'call'), ('h', 0x4718),
        ])
    raise RomError('Unknown Rage Fist hook')


def parts(base):
    codes = [slot()]
    addresses = [base]
    for factory in (count, copy, clear):
        addresses.append(base+sum(map(len, codes)))
        codes.append(factory(base))
    offsets = []
    for index in range(len(HOOKS)):
        offsets.append(sum(map(len, codes)))
        codes.append(entry(index, *addresses))
    return b''.join(codes)+encode_text(DESCRIPTION), offsets, sum(map(len, codes))


def hook(at, target):
    prefix = (struct.pack('<3H', 0x4B01, 0x4718, 0x46C0) if at & 2
              else struct.pack('<2H', 0x4B00, 0x4718))
    return prefix+struct.pack('<I', GBA_BASE+target+1)


def _dependencies(rom):
    from . import native_status_cure_on_hit, native_terastal_type_lock as type_lock

    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Rage Fist source fingerprint differs')
    substitute_hooks = native_status_cure_on_hit.native_dependency_hooks(rom)
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Rage Fist native source dependency differs')
        current = bytearray(rom.read(start, end-start))
        for at, before in zip(HOOKS, BEFORE):
            if start <= at < end:
                current[at-start:at-start+len(before)] = before
        for at, before in substitute_hooks:
            if start <= at and at+len(before) <= end:
                current[at-start:at-start+len(before)] = before
        for at in (0x1D54C4C, 0x521BC):
            if start <= at < end:
                if rom.pointer(at) != rom.pointer(0x4E9F0):
                    raise RomError('Rage Fist relocated native move-table reference differs')
                current[at-start:at-start+4] = rom.source[at:at+4]
        syrup_leave = 0x1D53560
        if start <= syrup_leave and syrup_leave+8 <= end:
            offset = syrup_leave-start
            original = rom.source[syrup_leave:syrup_leave+8]
            if current[offset:offset+8] != original:
                from . import native_syrup_bomb
                if dict(native_syrup_bomb.native_dependency_hooks(rom)).get(syrup_leave) != original:
                    raise RomError('Rage Fist requires the complete Syrup Bomb leave owner')
                current[offset:offset+8] = original
        current = type_lock.original_bytes(rom, start, current, (type_lock.TRANSFORM_GATE, type_lock.TRANSFORM))
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Rage Fist native live dependency differs')


def authorize(rom):
    _dependencies(rom)
    for at, before in zip(HOOKS, BEFORE):
        if rom.source[at:at+len(before)] != before:
            raise RomError('Rage Fist native hook source differs')
        if not rom._writable(at, at+len(before)):
            rom.authorize(at, at+len(before), 'Native Rage Fist hit, Transform and leave events')


def _runtime(rom):
    at = rom.pointer(POWER+4)-1
    # POWER points at its entry within a single complete registered allocation.
    candidate = next((a for a, b in rom.allocations if a <= at < b), None)
    if candidate is None:
        raise RomError('Rage Fist complete owned runtime is missing')
    payload, offsets, text_off = parts(GBA_BASE+candidate)
    if ((candidate, candidate+len(payload)) not in rom.allocations
            or rom.read(candidate, len(payload)) != payload
            or any(rom.read(a, len(old)) != hook(a, candidate+off)
                   for a, old, off in zip(HOOKS, BEFORE, offsets))):
        raise RomError('Rage Fist hooks or complete owned runtime differ')
    _dependencies(rom)
    if not tail.approved_extension(rom):
        raise RomError('Rage Fist requires the complete owned battle party tail')
    return candidate, text_off


def approved_native_dependency(rom):
    """Strict compatibility proof for readers hashing the original HP routine."""
    if all(rom.read(a, len(old)) == old for a, old in zip(HOOKS, BEFORE)):
        return False
    at, text_off = _runtime(rom)
    stats, names, descriptions = rom.pointer(0x4E9F0), rom.pointer(0x148), rom.pointer(0x1C3EFC)
    if (rom.read(stats+MOVE*12, 12) != ROW
            or decode_text(rom.read(names+MOVE*13, 13)) != NAME
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]
            or rom.pointer(descriptions+(MOVE-1)*4) != at+text_off):
        raise RomError('Rage Fist move identity, native row or owned description differs')
    return True


def approved_references(rom):
    if not approved_native_dependency(rom):
        return {}
    at, text_off = _runtime(rom)
    _, offsets, _ = parts(GBA_BASE+at)
    refs = {a+(6 if a & 2 else 4): GBA_BASE+at+off+1 for a, off in zip(HOOKS, offsets)}
    refs[rom.pointer(0x1C3EFC)+(MOVE-1)*4] = GBA_BASE+at+text_off
    return refs


def recognize(rom, ident, row, animation, descriptions):
    try:
        return (ident == MOVE and row == ROW and approved_native_dependency(rom)
                and animation == rom.source[ANIMATIONS+4:ANIMATIONS+8]
                and descriptions == rom.pointer(0x1C3EFC))
    except (RomError, ValueError, struct.error):
        return False


def valid_description(rom, ident, row, start, end):
    if not recognize(rom, ident, row, rom.read(ANIMATIONS+ident*4, 4), rom.pointer(0x1C3EFC)):
        return False
    at, text_off = _runtime(rom)
    return start == at+text_off and end == start+len(encode_text(DESCRIPTION))


def validate(project):
    try:
        approved_native_dependency(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Rage Fist: '+str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(a, len(old)) != old for a, old in zip(HOOKS, BEFORE)):
        raise RomError('Rage Fist hooks have already changed')
    if not tail.approved_extension(rom):
        raise RomError('Rage Fist requires the installed owned battle tail')
    stats, descriptions = rom.pointer(0x4E9F0), rom.pointer(0x1C3EFC)
    if (project.adapter.get_record('moves', MOVE)['name'] != NAME
            or rom.read(stats+MOVE*12, 12) != ROW
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Rage Fist requires the exact existing numeric move')
    with rom.transaction('Use native hit and leave events for Champions Rage Fist'):
        prototype, _, _ = parts(GBA_BASE)
        at = _allocate_best(rom, len(prototype), 0, len(rom.data))
        payload, offsets, text_off = parts(GBA_BASE+at)
        rom.write(at, payload)
        for hook_at, off in zip(HOOKS, offsets):
            rom.write(hook_at, hook(hook_at, at+off))
        rom.write_pointer(descriptions+(MOVE-1)*4, at+text_off)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'code': at, 'bytes': len(payload), 'hook_offsets': offsets,
            'heap_bytes': 0, 'counter_offset': tail.HITS, 'ruleset': 'GEN_CHAMPIONS'}
