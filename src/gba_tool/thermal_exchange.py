"""Reuse the native hit-trigger and burn-immunity paths for Thermal Exchange."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 345
HOOKS = (0x1D4696C, 0x1D46F56, 0x1D4BC1C, 0x1D47272)
BEFORE = (bytes.fromhex('ee2c00d1'), bytes.fromhex('039b112b'),
          bytes.fromhex('292c01d1'), bytes.fromhex('142b67d0'))
DESCRIPTION = '受到火属性招式攻击时攻击提高，不会灼伤。'
VENEER_SIZE = 12


def veneer(target):
    # The nearby veneer preserves r3 before reaching code outside BL range.
    return struct.pack('<4HI', 0xB408, 0x4B01, 0x4718, 0x46C0, target | 1)


def entry(at, index):
    return bytes.fromhex('08bcc046') + code(at + 4, index)


def code(at, index):
    words, labels, fixups, literals = [], {}, [], []

    def emit(*values):
        words.extend(values)

    def branch(condition, name):
        fixups.append((len(words), condition, name))
        emit(0)

    def literal(reg, value):
        literals.append((len(words), reg, value))
        emit(0)

    def jump(address):
        literal(0, address | 1)
        emit(0x4686, 0xBC01, 0x4770)

    if index == 1:
        emit(0x9B03)  # load type before saving r0 on the stack
    emit(0xB401)
    literal(0, ABILITY)
    emit(0x4284 if index in (0, 1, 2) else 0x4283)
    branch(1, 'legacy')
    if index == 0:
        jump(0x09D46F3C)
    elif index == 1:
        emit(0x2B0A)
        jump(0x09D46F5A)
    elif index == 2:
        jump(0x09D4BC20)
    else:
        jump(0x09D472F2)
    labels['legacy'] = len(words) * 2
    if index == 0:
        emit(0x2CEE)
        branch(0, 'equal')
        jump(0x09D46972)
        labels['equal'] = len(words) * 2
        jump(0x09D46970)
    elif index == 1:
        emit(0x2B11)
        jump(0x09D46F5A)
    elif index == 2:
        emit(0x2C29)
        branch(0, 'equal')
        jump(0x09D4BC24)
        labels['equal'] = len(words) * 2
        jump(0x09D4BC20)
    else:
        emit(0x2B14)
        branch(0, 'equal')
        jump(0x09D47276)
        labels['equal'] = len(words) * 2
        jump(0x09D47346)
    for pos, condition, name in fixups:
        delta = labels[name] - (pos * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254:
            raise RomError('Thermal Exchange branch out of range')
        words[pos] = 0xD000 | condition << 8 | ((delta // 2) & 0xFF)
    if len(words) % 2:
        emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for pos, reg, value in literals:
        offset = len(data) - ((pos * 2 + 4) & ~3)
        if offset % 4 or not 0 <= offset <= 1020:
            raise RomError('Thermal Exchange literal out of range')
        struct.pack_into('<H', data, pos * 2, 0x4800 | reg << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a + 4] != b for a, b in zip(HOOKS, BEFORE)):
        raise RomError('Thermal Exchange requires the verified UE55 source')
    for at in HOOKS:
        rom.authorize(at, at + 4, 'UE55 Thermal Exchange native ability hook')


def validate(project):
    rom = project.rom
    try:
        hooks = [rom.read(a, 4) for a in HOOKS]
        if tuple(hooks) == BEFORE:
            return []
        for index, (at, raw) in enumerate(zip(HOOKS, hooks)):
            near = _bl_target(GBA_BASE + at, raw) - GBA_BASE
            raw_veneer = rom.read(near, VENEER_SIZE)
            target = struct.unpack('<I', raw_veneer[8:])[0] - GBA_BASE - 1
            expected = entry(GBA_BASE + target, index)
            if ((near, near + VENEER_SIZE) not in rom.allocations
                    or raw_veneer != veneer(GBA_BASE + target)
                    or (target, target + len(expected)) not in rom.allocations
                    or rom.read(target, len(expected)) != expected):
                raise RomError('Thermal Exchange hook differs from its registered code')
        names = project.ability_addition.layout['names']
        if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '热交换':
            raise RomError('Thermal Exchange ID or full-width records are missing')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Thermal Exchange description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Thermal Exchange: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, 4) for at in HOOKS) != BEFORE:
        raise RomError('Thermal Exchange requires untouched hooks')
    names = project.ability_addition.layout['names']
    if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '热交换':
        raise RomError('Thermal Exchange ID or full-width records are missing')
    targets = []
    with rom.transaction('Reuse native hit and burn immunity for Thermal Exchange'):
        for index, hook in enumerate(HOOKS):
            lower, upper = hook + 4 - (1 << 22), hook + 4 + (1 << 22)
            near = None
            for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
                cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
                for a, b in sorted(rom.allocations) + [(end, end)]:
                    if b <= cursor:
                        continue
                    if cursor + VENEER_SIZE <= min(a, end):
                        near = rom.allocate(VENEER_SIZE, 4, at=cursor)
                        break
                    cursor = (max(cursor, b) + 3) & ~3
                if near is not None:
                    break
            if near is None:
                raise RomError('No approved space within Thumb branch reach for Thermal Exchange')
            targets.append(near)
        for index, (hook, near) in enumerate(zip(HOOKS, targets)):
            size = len(entry(GBA_BASE, index))
            target = rom.allocate(size, 4)
            rom.write(target, entry(GBA_BASE + target, index))
            rom.write(near, veneer(GBA_BASE + target))
            rom.write(hook, _bl(GBA_BASE + hook, GBA_BASE + near))
        description = encode_text(DESCRIPTION)
        text = rom.allocate(len(description))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return targets
