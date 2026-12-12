"""Reuse the native ability-block script for Good as Gold's status immunity."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY, HOOK = 358, 0x1D46698
BEFORE = bytes.fromhex('8e2b09d0ab2b05d0')
DESCRIPTION = '不会受到其他宝可梦的变化招式影响。'


def code(stats):
    jump = lambda target: [('h', 0xB401), ('ldr', 0, target | 1),
                           ('h', 0x4686, 0xBC01, 0x4770)]
    return _assemble([
        ('ldr', 3, 0x0203F008), ('h', 0x881B, 0xB407),
        ('ldr', 0, ABILITY), ('h', 0x4283), ('b', 1, 'legacy'),
        ('ldr', 0, 0x020241EA), ('h', 0x8800, 0x210C, 0x4348),
        ('ldr', 1, GBA_BASE + stats), ('h', 0x1840, 0x7A81, 0x2902),
        ('b', 1, 'legacy'),
        # Side/field/self-targeting moves do not target the ability holder.
        ('h', 0x7981, 0x2274, 0x4211), ('b', 1, 'legacy'),
        ('ldr', 0, 0x0202420B), ('h', 0x7801, 0x7840, 0x4288),
        ('b', 0, 'legacy'), ('h', 0xBC07), *jump(0x09D466C2),
        ('label', 'legacy'), ('h', 0xBC07, 0x2B8E), ('b', 0, 'overcoat'),
        ('h', 0x2BAB), ('b', 0, 'bulletproof'), *jump(0x09D466A0),
        ('label', 'overcoat'), *jump(0x09D466B0),
        ('label', 'bulletproof'), *jump(0x09D466AC),
    ])


def entry(stats):
    return code(stats)


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE:
        raise RomError('Good as Gold requires the verified native ability-block path')
    if not rom._writable(HOOK, HOOK + 8):
        rom.authorize(HOOK, HOOK + 8, 'UE55 Good as Gold status-move immunity')


def validate(project):
    try:
        rom = project.rom
        raw = rom.read(HOOK, 8)
        if raw == BEFORE:
            return []
        target = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
        expected = entry(project.adapter.move_offset('stats'))
        if (raw != hook(target) or (target, target + len(expected)) not in rom.allocations
                or rom.read(target, len(expected)) != expected):
            raise RomError('Good as Gold hook or allocated code differs')
        names = project.ability_addition.layout['names']
        if (project.ability_addition.record_width != 'added_ids_u16'
                or decode_text(rom.read(names + 13 * ABILITY, 13)) != '黄金之躯'):
            raise RomError('Good as Gold requires its full-width ability identity')
        description = encode_text(DESCRIPTION)
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        if ((text, text + len(description)) not in rom.allocations
                or not matches_text(rom, text, description)):
            raise RomError('Good as Gold description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Good as Gold: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    names = project.ability_addition.layout['names']
    if (rom.read(HOOK, 8) != BEFORE
            or project.ability_addition.record_width != 'added_ids_u16'
            or decode_text(rom.read(names + 13 * ABILITY, 13)) != '黄金之躯'):
        raise RomError('Good as Gold needs its untouched hook and added ability ID')
    payload = entry(project.adapter.move_offset('stats'))
    with rom.transaction('Reuse native ability-block script for Good as Gold'):
        target = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(target, payload)
        rom.write(HOOK, hook(target))
        description = encode_text(DESCRIPTION)
        text = rom.allocate(len(description))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': target, 'text': text, 'bytes': len(payload) + len(description)}
