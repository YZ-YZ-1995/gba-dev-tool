"""Reuse the native contact and damage modifier for Aura Guard."""
import struct

from .adapters import decode_text, encode_text
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 387
HOOK = 0x1D5F3A8
BEFORE = bytes.fromhex('f42b0cd0f62b11d0')
DESCRIPTION = '受到接触类招式的伤害会减半。'


def code():
    words, labels, branches, literals, calls = [], {}, [], [], []
    def emit(*values): words.extend(values)
    def branch(cond, label):
        branches.append((len(words), cond, label)); emit(0)
    def literal(reg, value):
        literals.append((len(words), reg, value)); emit(0)
    def jump(target):
        literal(0, target | 1); emit(0x4700)
    def call(target):
        literal(3, target | 1); calls.append(len(words)); emit(0, 0)
    literal(0, ABILITY)
    emit(0x4283)  # cmp r3, r0
    branch(1, 'legacy')
    emit(0x9903, 0x0030)  # original attacker, move
    call(0x09D5F064)
    emit(0x2800)
    branch(0, 'done')
    emit(0x2180, 0x0109, 0x0020)  # native 0x800 multiplier, damage
    call(0x09D5E2B2)
    emit(0x0004)  # damage result
    labels['done'] = len(words) * 2
    jump(0x09D5F408)
    labels['legacy'] = len(words) * 2
    emit(0x2BF4)
    branch(0, 'f4')
    emit(0x2BF6)
    branch(0, 'f6')
    jump(0x09D5F3B0)
    labels['f4'] = len(words) * 2
    jump(0x09D5F3C6)
    labels['f6'] = len(words) * 2
    jump(0x09D5F3D4)
    labels['trampoline'] = len(words) * 2
    emit(0x4718)  # bx r3; BL supplied a Thumb return address
    for pos, cond, label in branches:
        delta = labels[label] - (pos * 2 + 4)
        assert delta % 2 == 0 and -256 <= delta <= 254
        words[pos] = 0xD000 | cond << 8 | ((delta // 2) & 0xFF)
    if len(words) % 2: emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for pos in calls:
        data[pos*2:pos*2+4] = _bl(pos*2, labels['trampoline'])
    for pos, reg, value in literals:
        offset = len(data) - ((pos * 2 + 4) & ~3)
        assert offset % 4 == 0 and 0 <= offset <= 1020
        struct.pack_into('<H', data, pos * 2, 0x4800 | reg << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def hook(target):
    return struct.pack('<HHI', 0x4800, 0x4700, GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE:
        raise RomError('Aura Guard requires the verified damage dispatcher')
    rom.authorize(HOOK, HOOK+8, 'UE55 Aura Guard damage dispatch')


def validate(project):
    from .ability_summary_text import matches_text
    rom = project.rom
    try:
        actual = rom.read(HOOK, 8)
        if actual == BEFORE:
            return []
        if actual[:4] != bytes.fromhex('00480047'):
            raise RomError('Unexpected Aura Guard hook')
        target = struct.unpack('<I', actual[4:])[0] - GBA_BASE - 1
        payload = code()
        actual_code = rom.read(target, len(payload))
        if (target, target+len(payload)) not in rom.allocations or actual_code[4:] != payload[4:]:
            raise RomError('Aura Guard code differs from its registered allocation')
        if actual_code[:4] != payload[:4]:
            from .rocky_payload import _bl_target
            from . import purifying_salt_status
            from .thermal_exchange import veneer
            near = _bl_target(GBA_BASE + target, actual_code[:4]) - GBA_BASE
            raw_veneer = rom.read(near, 12)
            extension = struct.unpack('<I', raw_veneer[8:])[0] - GBA_BASE - 1
            expected = purifying_salt_status.damage_entry(target)
            actual_extension = rom.read(extension, len(expected))
            if actual_extension != expected:
                if (actual_extension != purifying_salt_status.damage_entry_stat_mode(target)
                        or purifying_salt_status.stat_timing_owner(rom) is None):
                    raise RomError('Purifying Salt stat timing is incomplete')
            if ((near, near+12) not in rom.allocations or raw_veneer != veneer(GBA_BASE + extension)
                    or (extension, extension+len(expected)) not in rom.allocations):
                raise RomError('Purifying Salt damage extension differs from its allocations')
        names = project.ability_addition.layout['names']
        if project.adapter.ability_count <= ABILITY or decode_text(rom.read(names + 13 * ABILITY, 13)) != '波导防护':
            raise RomError('Aura Guard ability ID does not match')
        descriptions = project.ability_addition.layout['descriptions']
        text = rom.pointer(descriptions + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Aura Guard description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Aura Guard: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('Aura Guard requires untouched damage dispatch')
    names = project.ability_addition.layout['names']
    if project.adapter.ability_count <= ABILITY or decode_text(rom.read(names + 13 * ABILITY, 13)) != '波导防护':
        raise RomError('Aura Guard ability ID does not match')
    with rom.transaction('Reuse native contact reduction for Aura Guard'):
        payload, description = code(), encode_text(DESCRIPTION)
        target = rom.allocate(len(payload), 4)
        text = rom.allocate(len(description))
        rom.write(target, payload)
        rom.write(text, description)
        rom.write(HOOK, hook(target))
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues: raise RomError(issues[0]['message'])
    return target
