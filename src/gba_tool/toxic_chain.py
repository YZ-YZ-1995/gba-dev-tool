"""Reuse the native Poison Touch status script for Toxic Chain."""
import struct

from .adapters import decode_text, encode_text
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 375
HOOKS = (0x1D474B2, 0x1D475B0)
BEFORE = (bytes.fromhex('8f2c5ed0'), bytes.fromhex('0822c24b'))
DESCRIPTION = '攻击时有时使对手陷入剧毒。'


def veneer(target):
    return struct.pack('<HHI', 0x4B00, 0x4718, target | 1)


def code():
    words = []
    literals = []

    def emit(*values):
        words.extend(values)

    def literal(reg, value):
        literals.append((len(words), reg, value))
        emit(0)

    def jump(address):
        emit(0xB402)
        literal(1, address)
        emit(0x468E, 0xBC02, 0x4770)

    emit(0xB402)
    literal(1, ABILITY)
    emit(0x428C, 0xBC02)
    legacy_branch = len(words)
    emit(0)
    # shortcut: a remaining substitute blocks Toxic Chain even if a sound move bypasses it; upgrade when damage ownership is available.
    emit(0xB407, 0x2358, 0x7871, 0x434B)
    literal(1, 0x02024084)
    emit(0x185B, 0x3350, 0x681B, 0x2201, 0x0612, 0x4213, 0xBC07)
    no_substitute = len(words)
    emit(0)
    jump(0x09D4854D)
    words[no_substitute] = 0xD000 | ((len(words) - no_substitute - 2) & 0xFF)
    emit(0x2001)
    jump(0x09D47575)
    words[legacy_branch] = 0xD100 | ((len(words) - legacy_branch - 2) & 0xFF)
    emit(0x2C8F)
    old_poison_touch = len(words)
    emit(0)
    jump(0x09D474B7)
    words[old_poison_touch] = 0xD000 | ((len(words) - old_poison_touch - 2) & 0xFF)
    jump(0x09D47575)
    if len(words) % 2:
        emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, reg, value in literals:
        offset = len(data) - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, 0x4800 | reg << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def status_code():
    return struct.pack('<10H2I',
        0xB401, 0x4804, 0x4284, 0xBC01, 0xD101, 0x2280, 0xE000, 0x2208,
        0x4B01, 0x4770, ABILITY, 0x02024218)


def program():
    # Both original sites overwrite r3; their BL return addresses identify the path.
    body = code() + status_code()
    literal = 12 + len(body)
    branch = (12 + len(code()) - 14) // 2
    dispatcher = struct.pack('<6H', 0x4673, 0xB402, 0x4900 | ((literal - 8) // 4),
                             0x428B, 0xBC02, 0xD000 | branch)
    return dispatcher + body + struct.pack('<I', 0x09D475B5)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a + 4] != b for a, b in zip(HOOKS, BEFORE)):
        raise RomError('Toxic Chain requires the verified Poison Touch dispatcher')
    for at in HOOKS:
        rom.authorize(at, at + 4, 'UE55 Toxic Chain native hit hook')


def validate(project):
    from .ability_summary_text import matches_text
    rom = project.rom
    try:
        hooks = tuple(rom.read(at, 4) for at in HOOKS)
        if hooks == BEFORE:
            return []
        near = _bl_target(GBA_BASE + HOOKS[0], hooks[0]) - GBA_BASE
        if (_bl_target(GBA_BASE + HOOKS[1], hooks[1]) - GBA_BASE != near
                or (near, near + 8) not in rom.allocations):
            raise RomError('Toxic Chain veneers are not registered')
        target = struct.unpack('<I', rom.read(near + 4, 4))[0] - GBA_BASE - 1
        payload = program()
        from . import toxic_chain_bypass
        if ((target, target + len(payload)) not in rom.allocations
                or (rom.read(target, len(payload)) != payload
                    and not toxic_chain_bypass.valid_payload(rom, target, payload))
                or rom.read(near, 8) != veneer(GBA_BASE + target)):
            raise RomError('Toxic Chain code differs from its registered allocation')
        names = project.ability_addition.layout['names']
        if (project.ability_addition.record_width != 'added_ids_u16'
                or decode_text(rom.read(names + 13 * ABILITY, 13)) != '毒锁链'):
            raise RomError('Toxic Chain ID or full-width records are missing')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Toxic Chain description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Toxic Chain: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, 4) for at in HOOKS) != BEFORE:
        raise RomError('Toxic Chain requires untouched hit hooks')
    names = project.ability_addition.layout['names']
    if (project.ability_addition.record_width != 'added_ids_u16'
            or decode_text(rom.read(names + 13 * ABILITY, 13)) != '毒锁链'):
        raise RomError('Toxic Chain ID or full-width records are missing')
    with rom.transaction('Reuse Poison Touch for Toxic Chain'):
        lower, upper = HOOKS[1] + 4 - (1 << 22), HOOKS[0] + 4 + (1 << 22)
        near = None
        for start, end in [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges:
            cursor, end = (max(start, lower) + 3) & ~3, min(end, upper)
            for a, b in sorted(rom.allocations) + [(end, end)]:
                if b <= cursor:
                    continue
                if cursor + 8 <= min(a, end):
                    near = rom.allocate(8, 4, at=cursor)
                    break
                cursor = (max(cursor, b) + 3) & ~3
            if near is not None:
                break
        if near is None:
            raise RomError('No approved space within Thumb branch reach for Toxic Chain')
        payload = program()
        target = rom.allocate(len(payload), 4)
        rom.write(target, payload)
        rom.write(near, veneer(GBA_BASE + target))
        for at in HOOKS:
            rom.write(at, _bl(GBA_BASE + at, GBA_BASE + near))
        text = encode_text(DESCRIPTION)
        text_at = rom.allocate(len(text))
        rom.write(text_at, text)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'veneer': near, 'code': target, 'bytes': 8 + len(payload) + len(text)}
