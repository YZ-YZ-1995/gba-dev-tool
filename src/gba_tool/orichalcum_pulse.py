"""Reuse native sun entry and sunny stat calculation for Orichalcum Pulse."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 363
HOOKS = (0x1D47996, 0x1D5F940)
BEFORE = (bytes.fromhex('792b01d1'), bytes.fromhex('432b00d1'))
DESCRIPTION = '出场时天气变晴，晴天时攻击提高。'


def _program(at, stat=False):
    words, labels, fixups, literals = [], {}, [], []

    def emit(*values):
        words.extend(values)

    def label(name):
        labels[name] = len(words) * 2

    def branch(condition, name):
        fixups.append((len(words), condition, name))
        emit(0)

    def literal(register, value):
        literals.append((len(words), register, value))
        emit(0)

    emit(0xB401)  # save r0
    literal(0, ABILITY)
    emit(0x4283)  # cmp r3, r0
    branch(1, 'legacy')
    emit(0xBC01)  # restore r0
    if stat:
        emit(0x9B03, 0x2B00)  # stack stat selector: zero is Attack
        branch(1, 'unchanged')
        emit(*struct.unpack('<HH', _bl(at + len(words) * 2, 0x09D45B54)))
        emit(0x2800)
        branch(0, 'unchanged')
        literal(3, 0x020243CC)
        emit(0x881A, 0x2386, 0x011B, 0x421A)  # active sun weather mask 0x860
        branch(0, 'unchanged')
        literal(6, 0x1555)  # engine fixed-point approximation of 4/3
        literal(3, 0x09D5FB1D)
        emit(0x4718)
        label('unchanged')
        literal(3, 0x09D5FB19)
        emit(0x4718)
    else:
        emit(0xB401)
        literal(0, 0x09D47C49)
        emit(0x4686, 0xBC01, 0x4770)

    label('legacy')
    emit(0xBC01, 0x2B43 if stat else 0x2B79)
    branch(1, 'different')
    emit(0xB401)
    literal(0, 0x09D5F945 if stat else 0x09D4799B)
    branch(14, 'return')
    label('different')
    emit(0xB401)
    literal(0, 0x09D5F947 if stat else 0x09D4799F)
    label('return')
    emit(0x4686, 0xBC01, 0x4770)

    for index, condition, name in fixups:
        delta = labels[name] - (index * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254:
            raise RomError('Orichalcum Pulse branch out of range')
        words[index] = (0xE000 | ((delta // 2) & 0x7FF)) if condition == 14 else (0xD000 | condition << 8 | ((delta // 2) & 0xFF))
    if len(words) % 2:
        emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, register, value in literals:
        offset = len(data) - ((index * 2 + 4) & ~3)
        if offset % 4 or not 0 <= offset <= 1020:
            raise RomError('Orichalcum Pulse literal out of range')
        struct.pack_into('<H', data, index * 2, 0x4800 | register << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a + 4] != b for a, b in zip(HOOKS, BEFORE)):
        raise RomError('Orichalcum Pulse requires the verified UE55 source')
    for at in HOOKS:
        rom.authorize(at, at + 4, 'UE55 Orichalcum Pulse native ability hook')


def validate(project):
    rom = project.rom
    try:
        hooks = [rom.read(a, 4) for a in HOOKS]
        if tuple(hooks) == BEFORE:
            return []
        extensions = []
        for index, (at, raw) in enumerate(zip(HOOKS, hooks)):
            target = _bl_target(GBA_BASE + at, raw) - GBA_BASE
            expected = _program(GBA_BASE + target, stat=bool(index))
            actual = rom.read(target, len(expected))
            if (target, target + len(expected)) not in rom.allocations or actual[4:] != expected[4:]:
                raise RomError('Orichalcum Pulse hook differs from its registered code')
            if actual[:4] != expected[:4]:
                from .hadron_engine import validate_extension
                validate_extension(project, target, bool(index))
                extensions.append(index)
        if extensions and len(extensions) != len(HOOKS):
            raise RomError('Hadron Engine needs both entry and stat hooks')
        names = project.ability_addition.layout['names']
        if decode_text(rom.read(names + 13 * ABILITY, 13)) != '绯红脉动':
            raise RomError('Orichalcum Pulse ID has a different name')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Orichalcum Pulse description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Orichalcum Pulse: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, 4) for at in HOOKS) != BEFORE:
        raise RomError('Orichalcum Pulse requires untouched hooks')
    names = project.ability_addition.layout['names']
    if decode_text(rom.read(names + 13 * ABILITY, 13)) != '绯红脉动':
        raise RomError('Orichalcum Pulse ID has a different name')
    targets = []
    with rom.transaction('Reuse native sun and Attack modifier for Orichalcum Pulse'):
        for index, hook in enumerate(HOOKS):
            size = len(_program(GBA_BASE + hook, stat=bool(index)))
            lower, upper = hook + 4 - (1 << 22), hook + 4 + (1 << 22)
            target = None
            for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
                cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
                for a, b in sorted(rom.allocations) + [(end, end)]:
                    if b <= cursor:
                        continue
                    if cursor + size <= min(a, end):
                        target = rom.allocate(size, 4, at=cursor)
                        break
                    cursor = (max(cursor, b) + 3) & ~3
                if target is not None:
                    break
            if target is None:
                raise RomError('No approved space in branch reach for Orichalcum Pulse')
            rom.write(target, _program(GBA_BASE + target, stat=bool(index)))
            rom.write(hook, _bl(GBA_BASE + hook, GBA_BASE + target))
            targets.append(target)
        description = encode_text(DESCRIPTION)
        text = rom.allocate(len(description))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return targets
