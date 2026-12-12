"""Reuse Berserk's damage trigger and Psych Up's stage format for two abilities."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

ANGER, COSTAR = 346, 368
HOOKS = (0x1D46A10, 0x1D47240, 0x1D4798C)
BEFORE = tuple(bytes.fromhex(value) for value in (
    'fe2c00d147e15223', 'b94803f0fbfe1422', '01d100f06ffd964d'))
DESCRIPTIONS = {
    ANGER: '受招式攻击降至半血时，攻击、特攻和速度提高，防御和特防降低。',
    COSTAR: '出场时，复制存活同伴的能力等级变化和聚气状态。',
}


def anger_dispatch():
    return _assemble([
        ('h', 0xB401), ('ldr', 0, ANGER), ('h', 0x4284), ('b', 1, 'old'),
        ('h', 0xBC01, 0x2E00), ('b', 0, 'no'),
        ('h', 0x2258, 0x437A), ('ldr', 3, 0x02024084), ('h', 0x189B, 0x8D18, 0x2800),
        ('b', 0, 'no'),
        ('h', 0x7E58, 0x280C), ('b', 1, 'check'),
        ('h', 0x7F18, 0x280C), ('b', 1, 'check'),
        ('h', 0x7ED8, 0x280C), ('b', 1, 'check'),
        ('h', 0x7E98, 0x2800), ('b', 1, 'check'),
        ('h', 0x7F58, 0x2800), ('b', 0, 'no'),
        # The native tail checks old/current HP, Sheer Force and multi-hit progress.
        ('label', 'check'), *_jump(0x09D47206), ('label', 'no'), *_jump(0x09D4854C),
        ('label', 'old'), ('h', 0xBC01, 0x2CFE), ('b', 0, 'equal'),
        ('h', 0x2352), *_jump(0x09D46A18),
        ('label', 'equal'), *_jump(0x09D46CA6),
    ])


def anger_select(script):
    return _assemble([
        ('ldr', 0, ANGER), ('h', 0x4284), ('b', 1, 'old'),
        ('ldr', 0, script), ('b', 14, 'apply'),
        ('label', 'old'), ('ldr', 0, 0x09D06DE8),
        ('label', 'apply'), *_call(0x09D4B03C), ('h', 0x2214),
        *_jump(0x09D47248), ('label', 'call'), ('h', 0x4718),
    ])


def costar_entry():
    return _assemble([
        ('h', 0x2800), ('b', 0, 'inactive'),
        ('ldr', 5, 0x0203F008), ('h', 0x882B, 0xB401),
        ('ldr', 0, COSTAR), ('h', 0x4283), ('b', 1, 'old'), ('h', 0xBC01, 0xB40F),
        ('h', 0x2002, 0x4078), *_call(0x09D5B0A4), ('h', 0x2800), ('b', 0, 'no'),
        ('h', 0x2102, 0x4079, 0x2258, 0x4351, 0x437A), ('ldr', 0, 0x02024084),
        ('h', 0x1809, 0x1812, 0x698B, 0x6193, 0x69CB, 0x61D3),
        # Copy only the native Focus Energy bit; preserve unrelated volatile state.
        ('h', 0x3150, 0x3250, 0x788B, 0x2010, 0x4003, 0x7891, 0x4381, 0x4319, 0x7091),
        ('h', 0x0038), ('ldr', 1, COSTAR), *_call(0x09D73A54),
        # shortcut: keep native silent copying until a dedicated Costar popup is added.
        ('label', 'no'), ('h', 0xBC0F), *_jump(0x09D48470),
        ('label', 'old'), ('h', 0xBC01), *_jump(0x09D47994),
        ('label', 'inactive'), *_jump(0x09D48470),
        ('label', 'call'), ('h', 0x4718),
    ])


def anger_script(base):
    # The shared native Berserk tail animates and prints each accepted change.
    routine = base + 6 + 5 * 11 + 1
    data = bytearray(bytes.fromhex('3a416f6dd009'))
    for change in (0x92, 0x95, 0x11, 0x14, 0x13):
        data.extend(bytes.fromhex('2e8e440202') + bytes([change]))
        data.extend(b'\x41' + struct.pack('<I', routine))
    data.extend(bytes.fromhex('3f89405960d00928f46dd009'))
    return bytes(data)


def _parts(base):
    first, copy = anger_dispatch(), costar_entry()
    second = anger_select(0)
    script = base + len(first) + len(second) + len(copy)
    return first + anger_select(script) + copy + anger_script(script), (
        0, len(first), len(first) + len(second))


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[at:at + 8] != old for at, old in zip(HOOKS, BEFORE))
            or rom.source[0x1D471EC:0x1D471F4] != bytes.fromhex('002e01d101f0acf9')
            or rom.source[0x1D47206:0x1D47214] != bytes.fromhex('998d1b8d49088b4201d901f09cf9')
            or rom.source[0x1D06DF4:0x1D06E04] != bytes.fromhex('290037430202015c60d009284b60d009')):
        raise RomError('Stat abilities require the verified Berserk and switch-in paths')
    for at in HOOKS:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'UE55 native Anger Shell and Costar checks')


def validate(project):
    try:
        rom = project.rom
        raw = tuple(rom.read(at, 8) for at in HOOKS)
        if raw == BEFORE:
            return []
        target = struct.unpack_from('<I', raw[0], 4)[0] - GBA_BASE - 1
        payload, offsets = _parts(GBA_BASE + target)
        if ((target, target + len(payload)) not in rom.allocations
                or rom.read(target, len(payload)) != payload
                or any(value != hook(target + off) for value, off in zip(raw, offsets))):
            raise RomError('Stat ability hooks or registered code differ')
        for ident, name in ((ANGER, '愤怒甲壳'), (COSTAR, '同台共演')):
            if (project.ability_addition.record_width != 'added_ids_u16'
                    or decode_text(rom.read(project.ability_addition.layout['names'] + 13 * ident, 13)) != name):
                raise RomError('Stat ability identity differs')
            text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ident)
            expected = encode_text(DESCRIPTIONS[ident])
            if ((text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected)):
                raise RomError('Stat ability description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Stat abilities: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, 8) for at in HOOKS) != BEFORE:
        raise RomError('Stat ability hooks have already changed')
    for ident, name in ((ANGER, '愤怒甲壳'), (COSTAR, '同台共演')):
        if (project.ability_addition.record_width != 'added_ids_u16'
                or decode_text(rom.read(project.ability_addition.layout['names'] + 13 * ident, 13)) != name):
            raise RomError('Stat abilities require their allocated full-width identities')
    with rom.transaction('Reuse Berserk and Psych Up for Anger Shell and Costar'):
        payload, _ = _parts(GBA_BASE)
        target = _allocate_best(rom, len(payload), 0, len(rom.data))
        payload, offsets = _parts(GBA_BASE + target)
        rom.write(target, payload)
        for at, off in zip(HOOKS, offsets):
            rom.write(at, hook(target + off))
        texts = []
        for ident, description in DESCRIPTIONS.items():
            data = encode_text(description)
            text = _allocate_best(rom, len(data), 0, len(rom.data))
            rom.write(text, data)
            rom.write_pointer(project.ability_addition.layout['descriptions'] + ident * 4, text)
            texts.append(text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'abilities': [ANGER, COSTAR], 'code': target, 'text': texts,
            'bytes': len(payload) + sum(len(encode_text(x)) for x in DESCRIPTIONS.values()),
            'costar_popup': False}
