"""Reuse Unseen Fist's native protection handling for Piercing Drill."""
import struct

from .adapters import decode_text, encode_text
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 381
HOOK = 0x1D48688
BEFORE = bytes.fromhex('029030782d0e01f0')
DESCRIPTION = '接触类招式能穿透对手的守住。'


def code():
    words = [0x9002, 0x7830, 0x0E2D, 0, 0, 0, 0x2800, 0xD104,
             0x7830, 0, 0, 0, 0, 0, 0x4718, 0x4718]
    # Both native ability checks return to this routine, keeping the original
    # contact check and protection branches untouched.
    for index in (4, 11):
        words[index:index + 2] = struct.unpack('<HH', _bl(index * 2, 30))
    literals = [(3, 3, 0x09D497B9), (9, 1, ABILITY),
                (10, 3, 0x09D497B9), (13, 3, 0x09D48693)]
    data = bytearray(struct.pack('<16H', *words))
    for index, reg, value in literals:
        offset = len(data) - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, 0x4800 | reg << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def hook(target):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE:
        raise RomError('Piercing Drill requires the verified Unseen Fist protection check')
    rom.authorize(HOOK, HOOK + 8, 'UE55 Piercing Drill protection check')


def validate(project):
    from .ability_summary_text import matches_text
    rom = project.rom
    try:
        actual = rom.read(HOOK, 8)
        if actual == BEFORE:
            return []
        if actual[:4] != bytes.fromhex('004b1847'):
            raise RomError('Unexpected Piercing Drill hook')
        target = struct.unpack('<I', actual[4:])[0] - GBA_BASE - 1
        payload = code()
        if (target, target + len(payload)) not in rom.allocations or rom.read(target, len(payload)) != payload:
            raise RomError('Piercing Drill code differs from its registered allocation')
        names = project.ability_addition.layout['names']
        if (project.ability_addition.record_width != 'added_ids_u16'
                or project.adapter.ability_count <= ABILITY
                or decode_text(rom.read(names + 13 * ABILITY, 13)) != '贯穿钻'):
            raise RomError('Piercing Drill ability ID or full-width records differ')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        description = encode_text(DESCRIPTION)
        if (text, text + len(description)) not in rom.allocations or not matches_text(rom, text, description):
            raise RomError('Piercing Drill description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Piercing Drill: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('Piercing Drill requires the untouched Unseen Fist hook')
    names = project.ability_addition.layout['names']
    if (project.ability_addition.record_width != 'added_ids_u16'
            or project.adapter.ability_count <= ABILITY
            or decode_text(rom.read(names + 13 * ABILITY, 13)) != '贯穿钻'):
        raise RomError('Piercing Drill ability ID or full-width records differ')
    with rom.transaction('Reuse Unseen Fist for Piercing Drill'):
        payload, description = code(), encode_text(DESCRIPTION)
        target = rom.allocate(len(payload), 4)
        text = rom.allocate(len(description))
        rom.write(target, payload)
        rom.write(text, description)
        rom.write(HOOK, hook(target))
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': target, 'bytes': len(payload) + len(description)}
