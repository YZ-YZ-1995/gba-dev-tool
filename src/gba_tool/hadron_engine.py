"""Reuse native Electric Surge and the existing attack-stat modifier."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from . import orichalcum_pulse as pulse

ABILITY = 364
DESCRIPTION = '出场时变为电气场地，电场时特攻提高。'


def code(at, old, stat=False):
    words, labels, branches, literals = [], {}, [], []

    def emit(*items):
        words.extend(items)

    def label(name):
        labels[name] = len(words) * 2

    def branch(condition, name):
        branches.append((len(words), condition, name))
        emit(0)

    def literal(reg, value):
        literals.append((len(words), reg, value))
        emit(0)

    def jump(target):
        emit(0xB401)
        literal(0, target | 1)
        emit(0x4686, 0xBC01, 0x4770)

    emit(0xB401)
    literal(0, ABILITY)
    emit(0x4283)
    branch(1, 'legacy')
    emit(0xBC01)
    if stat:
        emit(0x9B03, 0x2B01)
        branch(1, 'unchanged')
        literal(3, 0x02024218)
        emit(0x681B, 0x33D4, 0x681B, 0x20F0, 0x0240, 0x4203)
        branch(0, 'unchanged')
        literal(6, 0x1555)
        jump(0x09D5FB1C)
        label('unchanged')
        jump(0x09D5FB18)
    else:
        jump(0x09D48040)
    label('legacy')
    emit(0xBC01, 0xB401)
    literal(0, 363)
    emit(0xB402)
    literal(1, old + 4 | 1)
    emit(0x468E, 0xBC02, 0x4770)

    for index, condition, name in branches:
        delta = labels[name] - (index * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254:
            raise RomError('Hadron Engine branch out of range')
        words[index] = 0xD000 | condition << 8 | ((delta // 2) & 0xff)
    if len(words) % 2:
        emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, register, value in literals:
        offset = len(data) - ((index * 2 + 4) & ~3)
        if offset % 4 or not 0 <= offset <= 1020:
            raise RomError('Hadron Engine literal out of range')
        struct.pack_into('<H', data, index * 2, 0x4800 | register << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def validate_extension(project, old, stat):
    rom = project.rom
    target = pulse._bl_target(GBA_BASE + old, rom.read(old, 4)) - GBA_BASE
    expected = code(GBA_BASE + target, GBA_BASE + old, stat)
    if (target, target + len(expected)) not in rom.allocations or rom.read(target, len(expected)) != expected:
        raise RomError('Hadron Engine extension differs from its registered code')
    names = project.ability_addition.layout['names']
    if decode_text(rom.read(names + 13 * ABILITY, 13)) != '强子引擎':
        raise RomError('Hadron Engine ID has a different name')
    text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
    expected_text = encode_text(DESCRIPTION)
    if (text, text + len(expected_text)) not in rom.allocations or not matches_text(rom, text, expected_text):
        raise RomError('Hadron Engine description differs')


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Hadron Engine requires verified source')
    issues = pulse.validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    names = project.ability_addition.layout['names']
    if decode_text(rom.read(names + 13 * ABILITY, 13)) != '强子引擎':
        raise RomError('Hadron Engine ID has a different name')
    with rom.transaction('Reuse Electric Surge and terrain stat path for Hadron Engine'):
        targets = []
        for index, hook in enumerate(pulse.HOOKS):
            old = pulse._bl_target(GBA_BASE + hook, rom.read(hook, 4)) - GBA_BASE
            expected = pulse._program(GBA_BASE + old, bool(index))
            if rom.read(old, len(expected)) != expected:
                raise RomError('Hadron Engine requires unmodified Orichalcum Pulse helpers')
            size = len(code(GBA_BASE + old, GBA_BASE + old, bool(index)))
            lower, upper = old + 4 - (1 << 22), old + 4 + (1 << 22)
            at = None
            for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
                cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
                for a, b in sorted(rom.allocations) + [(end, end)]:
                    if b <= cursor:
                        continue
                    if cursor + size <= min(a, end):
                        at = rom.allocate(size, 4, at=cursor)
                        break
                    cursor = (max(cursor, b) + 3) & ~3
                if at is not None:
                    break
            if at is None:
                raise RomError('No approved space for Hadron Engine')
            rom.write(at, code(GBA_BASE + at, GBA_BASE + old, bool(index)))
            rom.write(old, pulse._bl(GBA_BASE + old, GBA_BASE + at))
            targets.append(at)
        text = encode_text(DESCRIPTION)
        at = rom.allocate(len(text))
        rom.write(at, text)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, at)
        issues = pulse.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return targets
