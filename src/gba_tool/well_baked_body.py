"""Reuse Sap Sipper's absorb dispatcher for Well-Baked Body."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 348
HOOK = 0x1D46766
BEFORE = bytes.fromhex('9d2b60d0')
DESCRIPTION = '受到火属性招式攻击时不会受伤，防御大幅提高。'
VENEER_SIZE = 8


def veneer(target):
    # Both original destinations overwrite r2 before using it.
    return struct.pack('<HHI', 0x4A00, 0x4710, target | 1)


def entry(at):
    words, labels, branches, literals = [], {}, [], []
    def emit(*items):
        words.extend(items)
    def branch(cond, label):
        branches.append((len(words), cond, label))
        emit(0)
    def literal(value):
        literals.append((len(words), value))
        emit(0)
    def jump(target):
        emit(0xB401)
        literal(target | 1)
        emit(0x4686, 0xBC01, 0x4770)
    emit(0xB401)
    literal(ABILITY)
    emit(0x4283)  # cmp r3, r0
    branch(1, 'legacy')
    emit(0x9804, 0x280A)  # original stack type; saved r0 adds four bytes
    branch(1, 'fail')
    emit(0xBC01, 0x2212)  # Sap Sipper's native stat script: Defense +2
    jump(0x09D4855A)
    labels['fail'] = len(words) * 2
    emit(0xBC01)
    jump(0x09D4854C)
    labels['legacy'] = len(words) * 2
    emit(0xBC01, 0x2B9D)
    branch(0, 'sap_sipper')
    jump(0x09D4676A)
    labels['sap_sipper'] = len(words) * 2
    jump(0x09D4682C)
    for pos, cond, label in branches:
        delta = labels[label] - (pos * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254:
            raise RomError('Well-Baked Body branch out of range')
        words[pos] = 0xD000 | cond << 8 | ((delta // 2) & 0xFF)
    if len(words) % 2:
        emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for pos, value in literals:
        offset = len(data) - ((pos * 2 + 4) & ~3)
        if offset % 4 or not 0 <= offset <= 1020:
            raise RomError('Well-Baked Body literal out of range')
        struct.pack_into('<H', data, pos * 2, 0x4800 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Well-Baked Body requires the verified absorb dispatcher')
    rom.authorize(HOOK, HOOK + 4, 'UE55 Well-Baked Body absorb dispatcher')


def validate(project):
    rom = project.rom
    try:
        hook = rom.read(HOOK, 4)
        if hook == BEFORE:
            return []
        near = _bl_target(GBA_BASE + HOOK, hook) - GBA_BASE
        raw = rom.read(near, VENEER_SIZE)
        target = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
        code = entry(GBA_BASE + target)
        if ((near, near + VENEER_SIZE) not in rom.allocations or raw != veneer(GBA_BASE + target)
                or (target, target + len(code)) not in rom.allocations or rom.read(target, len(code)) != code):
            raise RomError('Well-Baked Body code differs from its allocation')
        names = project.ability_addition.layout['names']
        if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '焦香之躯':
            raise RomError('Well-Baked Body ID or full-width records are missing')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Well-Baked Body description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Well-Baked Body: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Well-Baked Body requires the untouched absorb dispatcher')
    names = project.ability_addition.layout['names']
    if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names + 13 * ABILITY, 13)) != '焦香之躯':
        raise RomError('Well-Baked Body ID or full-width records are missing')
    with rom.transaction('Reuse Sap Sipper for Well-Baked Body'):
        lower, upper = HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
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
            raise RomError('No approved space within Thumb branch reach for Well-Baked Body')
        code = entry(GBA_BASE)
        target = rom.allocate(len(code), 4)
        rom.write(target, entry(GBA_BASE + target))
        rom.write(near, veneer(GBA_BASE + target))
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + near))
        text = encode_text(DESCRIPTION)
        text_at = rom.allocate(len(text))
        rom.write(text_at, text)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return near
