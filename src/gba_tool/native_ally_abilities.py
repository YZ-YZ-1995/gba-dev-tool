"""Hospitality and Mind's Eye reuse native entry, healing and Keen Eye paths."""
import hashlib
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MIND, HOSPITALITY = 372, 374
HOOKS = (0x1D47B30, 0x1D4B530, 0x1D48A38, 0x1D6C6E8)
BEFORE = tuple(bytes.fromhex(x) for x in (
    'ff3293420ed05622', '71211800fef740f9', '039a804b5200d35a', '39d00cd81d2c5bd0'))
DESCRIPTIONS = {
    MIND: '一般和格斗招式能击中幽灵，不受命中降低和对手闪避提高影响。',
    HOSPITALITY: '出场时，回复存活同伴最大HP的四分之一。',
}
# BS_SCRIPTING is the existing +0x17 byte, distinct from attacker and target.
# The native commands animate the health bar and emit REQUEST_HP_BATTLE.
HEAL_SCRIPT = bytes.fromhex('0b0a0c0a3a3f')
EVIDENCE = (
    (0x1D47B2E, '5022'),
    (0x1D48A40, '332b05d10398fdf739f8002800d00627'),
    (0x1D6C756, '062f00d0c3e0c0e0'),
    (0x1D46860, '3021634b18680b007b43c3185b789b065b0f01d001f03cfe'),
    (0x1D4AFDA, '0c4b d87d 12e0'),
    (0x1D7714C, '1948d509'),
    (0x1D77150, '0949d509'),
)
DEPENDENCIES = (
    (0x1D47918, 0x1D47984, '04e8744f518a056027574f58886f70926c01d7f2abfb6afbb57739af6b5b28b2'),
    (0x1D54818, 0x1D54908, '211ccd9a9251c508e914a54e9a01f3b7ca108dab4b492a9a8cc7377148cd2c55'),
    (0x1D54908, 0x1D54CD8, '6fd5dbae36577302d53f90d2943c8a8e5b7b147d9becdbcb0a5735174ef768f5'),
    (0x1D4AFA8, 0x1D4B018, 'f3fdc8ca3457f7cc2a592a79627014972e594bf96c22a95bfba4a894f708aaaa'),
    (0x1D5B0A4, 0x1D5B0D8, '7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x1D489C4, 0x1D48D20, '8debdb40d055cac9152824014eea7b9e8d4cbe1ba1bdddebe139f5ed2071826c'),
    (0x1D4B4A8, 0x1D4B614, '36f8d7af21efccf6b88032777543a667b5b70f729d2f3b15b5664644e7c87589'),
)


def entry(index, script=0):
    if index == 0:
        return _assemble([
            ('ldr', 3, 0x0203F008), ('h', 0x881B, 0xB401),
            ('ldr', 0, HOSPITALITY), ('h', 0x4283), ('b', 1, 'old'),
            ('h', 0xBC01, 0xB40F, 0x0038), *_call(0x09D5B0A4),
            ('h', 0x2800), ('b', 0, 'no'),
            ('h', 0x2002, 0x4078), *_call(0x09D5B0A4),
            ('h', 0x2800), ('b', 0, 'no'),
            ('h', 0x2102, 0x4079, 0x2258, 0x434A),
            ('ldr', 0, 0x02024084), ('h', 0x1880, 0x8D03, 0x8D82, 0x4293),
            ('b', 2, 'no'),
            ('h', 0x2330, 0x434B), ('ldr', 0, 0x02024218),
            ('h', 0x6800, 0x18C0, 0x7843, 0x2038, 0x4203), ('b', 1, 'no'),
            ('h', 0x0892), ('b', 1, 'amount'), ('h', 0x2201),
            ('label', 'amount'), ('h', 0x4252), ('ldr', 3, 0x020241F0), ('h', 0x601A),
            ('ldr', 3, 0x02024474), ('h', 0x75D9),
            ('ldr', 0, script), *_call(0x09D4B074),
            ('h', 0xBC0F), *_jump(0x09D48548),
            ('label', 'no'), ('h', 0xBC0F), *_jump(0x09D48470),
            ('label', 'old'), ('h', 0xBC01, 0x2250, 0x32FF, 0x4293),
            ('b', 0, 'pastel'), ('h', 0x2256), *_jump(0x09D47B38),
            ('label', 'pastel'), *_jump(0x09D47B54),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 1:
        # The entry jump uses r1 so the original attacker in r3 survives.
        # Only the type-immunity comparison gains the Scrappy alias: Mind's Eye
        # must not inherit Scrappy's separate Intimidate immunity.
        return _assemble([
            ('h', 0xB40C, 0x0018, 0x2171), *_call(0x09D497B8),
            ('h', 0x2800), ('b', 1, 'done'),
            ('h', 0x9801), ('ldr', 1, MIND), *_call(0x09D497B8),
            ('label', 'done'), ('h', 0xBC0C), *_jump(0x09D4B538),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 2:
        # Restore the stolen ability load; the existing Keen Eye validity check
        # still examines the true u16 identity and its suppression state.
        return _assemble([
            ('h', 0x9A03), ('ldr', 3, 0x0203F000), ('h', 0x0052, 0x5AD3, 0xB401),
            ('ldr', 0, MIND), ('h', 0x4283), ('b', 1, 'old'), ('h', 0x2333),
            ('label', 'old'), ('h', 0xBC01), *_jump(0x09D48A40),
        ])
    if index == 3:
        # r4 was already masked by native suppression / Mold Breaker checks.
        return _assemble([
            ('h', 0xB401), ('ldr', 0, MIND), ('h', 0x4284, 0xBC01),
            ('b', 0, 'keen'), ('h', 0x2C34), ('b', 0, 'hyper'),
            ('b', 8, 'upper'), ('h', 0x2C1D), ('b', 0, 'clear'),
            *_jump(0x09D6C6F0),
            ('label', 'keen'), *_jump(0x09D6C756),
            ('label', 'hyper'), *_jump(0x09D6C75E),
            ('label', 'upper'), *_jump(0x09D6C706),
            ('label', 'clear'), *_jump(0x09D6C7A8),
        ])
    raise RomError('Unknown ally ability hook')


def _parts(base):
    code = [entry(i) for i in range(4)]
    script = base + sum(map(len, code))
    code[0] = entry(0, script)
    offsets, length = [], 0
    for data in code:
        offsets.append(length)
        length += len(data)
    return b''.join(code) + HEAL_SCRIPT, offsets


def hook(index, target):
    register = 1 if index == 1 else 3
    return struct.pack('<HHI', 0x4800 | register << 8, 0x4700 | register << 3,
                       GBA_BASE + target + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[a:a + 8] != b for a, b in zip(HOOKS, BEFORE))
            or any(rom.source[a:a + len(bytes.fromhex(h))] != bytes.fromhex(h)
                   for a, h in EVIDENCE)):
        raise RomError('Ally abilities require verified native healing and accuracy paths')
    for at in HOOKS:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'UE55 Hospitality and Mind\'s Eye native checks')


def _identities(project):
    if project.ability_addition.record_width != 'added_ids_u16':
        raise RomError('Ally abilities require full-width added ability identities')
    names = project.ability_addition.layout['names']
    for ident, name in ((MIND, '心眼'), (HOSPITALITY, '款待')):
        if decode_text(project.rom.read(names + 13 * ident, 13)) != name:
            raise RomError('Ally ability identity differs')


def _dependencies(project):
    rom = project.rom
    from . import native_mega_sol_accuracy as solar_accuracy
    from . import native_rage_fist as rage
    from . import native_status_cure_on_hit
    rage_active = rage.approved_native_dependency(rom)
    substitute_hooks = native_status_cure_on_hit.native_dependency_hooks(rom)
    solar_at = solar_accuracy.SUN
    solar_before = solar_accuracy.HOOKS[solar_at]
    solar_changed = rom.read(solar_at, len(solar_before)) != solar_before
    if solar_changed and not solar_accuracy.approved_references(rom):
        raise RomError('Ally abilities require the complete Mega Sol accuracy owner')
    for start, end, digest in DEPENDENCIES:
        actual = bytearray(rom.read(start, end - start))
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Ally ability native source dependency differs')
        # The expanded move table has two typed references in these functions.
        # All other native bytes, except our separately checked hooks, stay exact.
        for at in (0x1D54C4C, 0x1D48C40):
            if start <= at and at + 4 <= end:
                if rom.pointer(at) != project.move_addition.offset('stats'):
                    raise RomError('Ally ability native move-table reference differs')
                actual[at - start:at - start + 4] = rom.source[at:at + 4]
        for at, before in zip(HOOKS, BEFORE):
            if start <= at and at + len(before) <= end:
                actual[at - start:at - start + len(before)] = before
        for at, before in substitute_hooks:
            if start <= at and at + len(before) <= end:
                actual[at - start:at - start + len(before)] = before
        if rage_active and start <= rage.DAMAGE and rage.DAMAGE + len(rage.BEFORE[1]) <= end:
            actual[rage.DAMAGE-start:rage.DAMAGE-start+len(rage.BEFORE[1])] = rage.BEFORE[1]
        if solar_changed and start <= solar_at and solar_at + len(solar_before) <= end:
            actual[solar_at-start:solar_at-start+len(solar_before)] = solar_before
        if hashlib.sha256(actual).hexdigest() != digest:
            raise RomError('Ally ability native live dependency differs')
    for at, expected in EVIDENCE:
        raw = bytes.fromhex(expected)
        if rom.read(at, len(raw)) == raw:
            continue
        from . import native_bisharp_evolution as bisharp
        if at != bisharp.HP_HOOK or raw != bisharp.HP_BEFORE or not bisharp.approved_hp_dispatch(rom):
            raise RomError('Ally ability native command dependency differs')


def validate(project):
    from .ability_summary_text import matches_text
    try:
        rom = project.rom
        raw = tuple(rom.read(a, 8) for a in HOOKS)
        if raw == BEFORE:
            return []
        target = struct.unpack_from('<I', raw[0], 4)[0] - GBA_BASE - 1
        payload, offsets = _parts(GBA_BASE + target)
        if ((target, target + len(payload)) not in rom.allocations
                or rom.read(target, len(payload)) != payload
                or any(x != hook(i, target + off) for i, (x, off) in enumerate(zip(raw, offsets)))):
            raise RomError('Ally ability hooks or complete registered runtime differ')
        _identities(project)
        _dependencies(project)
        for ident, description in DESCRIPTIONS.items():
            at = rom.pointer(project.ability_addition.layout['descriptions'] + ident * 4)
            expected = encode_text(description)
            if ((at, at + len(expected)) not in rom.allocations
                    or not matches_text(rom, at, expected)):
                raise RomError('Ally ability description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Ally abilities: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(a, 8) for a in HOOKS) != BEFORE:
        raise RomError('Ally ability hooks have already changed')
    _identities(project)
    _dependencies(project)
    with rom.transaction('Reuse native healing and Keen Eye for Hospitality and Mind\'s Eye'):
        payload, _ = _parts(GBA_BASE)
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        payload, offsets = _parts(GBA_BASE + at)
        rom.write(at, payload)
        for index, (hook_at, offset) in enumerate(zip(HOOKS, offsets)):
            rom.write(hook_at, hook(index, at + offset))
        texts = []
        for ident, description in DESCRIPTIONS.items():
            data = encode_text(description)
            text = _allocate_best(rom, len(data), 0, len(rom.data))
            rom.write(text, data)
            rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ident, text)
            texts.append(text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'abilities': [MIND, HOSPITALITY], 'code': at, 'text': texts,
            'bytes': len(payload) + sum(len(encode_text(x)) for x in DESCRIPTIONS.values()),
            'hospitality_popup': False}
