"""Reuse the native Flame Body status script for Spicy Spray."""
import struct

from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from . import toxic_chain, toxic_chain_bypass

ABILITY = 384
HOOKS = (0x1D46A20, 0x1D46B12)
BEFORE = (bytes.fromhex('fd2c00d1bfe101f0'), bytes.fromhex('fff703fa0406240e01f0'))
DESCRIPTION = '受到招式伤害时会灼伤攻击者。'


def code(second, bypass=0):
    words, literals, labels, branches = [], [], {}, []
    def emit(*values):
        words.extend(values)
    def literal(reg, value):
        literals.append((len(words), reg, value))
        emit(0)
    def branch(condition, name):
        branches.append((len(words), condition, name))
        emit(0)
    def label(name):
        labels[name] = len(words) * 2
    def jump(target):
        literal(3, target | 1)
        emit(0x4718)
    if not second:
        literal(3, ABILITY)
        emit(0x429C)
        branch(1, 'old')
        emit(0xB440)
        literal(6, 0x0202420B)
        emit(0, 0, 0xBC40)
        branch(1, 'fail')
        jump(0x09D46AA0)
        label('substitute')
        jump(bypass)
        words[5:7] = struct.unpack('<HH', _bl(10, labels['substitute']))
        label('old')
        emit(0x2CFD)
        branch(1, 'fail')
        jump(0x09D46DA6)
        label('fail')
        jump(0x09D4854C)
    else:
        emit(0, 0, 0x0604, 0x0E24)
        jump(0x09D48480)
        label('helper')
        literal(3, ABILITY)
        emit(0x429C)
        branch(1, 'old')
        emit(0xB510, 0x1C04)
        jump(0x09D45F32)
        label('old')
        jump(0x09D45F1C)
        words[:2] = struct.unpack('<HH', _bl(0, labels['helper']))
    for index, condition, name in branches:
        delta = labels[name] - (index * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254:
            raise RomError('Spicy Spray branch is out of range')
        words[index] = 0xD000 | condition << 8 | ((delta // 2) & 255)
    if len(words) % 2:
        emit(0x46C0)
    result = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, register, value in literals:
        delta = len(result) - ((index * 2 + 4) & ~3)
        if delta % 4 or not 0 <= delta <= 1020:
            raise RomError('Spicy Spray literal is out of range')
        struct.pack_into('<H', result, index * 2, 0x4800 | register << 8 | delta // 4)
        result.extend(struct.pack('<I', value))
    return bytes(result)


def bypass_address(project):
    if toxic_chain.validate(project):
        raise RomError('Spicy Spray requires the verified Toxic Chain substitute helper')
    target = toxic_chain_bypass.payload(project)
    at = _bl_target(GBA_BASE + target + toxic_chain_bypass.OFFSET,
                    project.rom.read(target + toxic_chain_bypass.OFFSET, 4)) - GBA_BASE
    if ((at, at + len(toxic_chain_bypass.code())) not in project.rom.allocations
            or project.rom.read(at, len(toxic_chain_bypass.code())) != toxic_chain_bypass.code()):
        raise RomError('Spicy Spray requires the corrected substitute helper')
    return GBA_BASE + at


def hooks(at1, at2):
    return (struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at1 + 1),
            struct.pack('<HHHI', 0x4B01, 0x4718, 0x46C0, GBA_BASE + at2 + 1))


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a + len(b)] != b for a, b in zip(HOOKS, BEFORE)):
        raise RomError('Spicy Spray requires the verified native hit dispatcher')
    for at, original in zip(HOOKS, BEFORE):
        rom.authorize(at, at + len(original), 'UE55 Spicy Spray native hit hook')


def validate(project):
    from .ability_summary_text import matches_text
    rom = project.rom
    try:
        actual = tuple(rom.read(at, len(raw)) for at, raw in zip(HOOKS, BEFORE))
        if actual == BEFORE:
            return []
        at1 = struct.unpack_from('<I', actual[0], 4)[0] - GBA_BASE - 1
        at2 = struct.unpack_from('<I', actual[1], 6)[0] - GBA_BASE - 1
        if actual != hooks(at1, at2):
            raise RomError('Spicy Spray hooks differ')
        for at, expected in ((at1, code(False, bypass_address(project))), (at2, code(True))):
            from .toxic_debris import patched_spicy
            if ((at, at + len(expected)) not in rom.allocations
                    or (rom.read(at, len(expected)) != expected
                        and (at != at1 or not patched_spicy(project, at, expected)))):
                raise RomError('Spicy Spray code differs from its registered allocation')
        names = project.ability_addition.layout['names']
        if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '辣椒喷发':
            raise RomError('Spicy Spray ability ID or record width differs')
        expected = encode_text(DESCRIPTION)
        at = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        if (at, at + len(expected)) not in rom.allocations or not matches_text(rom, at, expected):
            raise RomError('Spicy Spray description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Spicy Spray: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, len(raw)) for at, raw in zip(HOOKS, BEFORE)) != BEFORE:
        raise RomError('Spicy Spray requires untouched hooks')
    bypass = bypass_address(project)
    names = project.ability_addition.layout['names']
    if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '辣椒喷发':
        raise RomError('Spicy Spray ability ID or record width differs')
    with rom.transaction('Reuse Flame Body status for Spicy Spray'):
        programs = (code(False, bypass), code(True))
        addresses = [rom.allocate(len(program), 4) for program in programs]
        for at, program in zip(addresses, programs):
            rom.write(at, program)
        for at, patch in zip(HOOKS, hooks(*addresses)):
            rom.write(at, patch)
        description = encode_text(DESCRIPTION)
        text = rom.allocate(len(description))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': addresses, 'bytes': sum(map(len, programs)) + len(description)}
