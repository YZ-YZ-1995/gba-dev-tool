"""Reuse Meteor Beam's charging and Special Attack script for Electro Shot."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 992, 877
DISPATCH = 0x1D79FA4
BEFORE = bytes.fromhex('e939d609')
TEMPLATE_ROW = bytes.fromhex('4778055a0a00000032140102')
NUMERIC_ROW = bytes.fromhex('00820d640a00000032000109')
ROW = bytes.fromhex('47820d640a00000032140102')
DESCRIPTION = '蓄力提高特攻。雨天立即攻击。'
# shortcut: borrow Meteor Beam's animation until a dedicated animation exists.


def entry():
    words = [0xB510, 0, 0x8824, 0, 0x429C, 0,
             0, 0x4678, 0x3005, 0x4686, 0x4718, 0x2800, 0,
             0, 0x881B, 0, 0x4213, 0,
             0, 0, 0x601A, 0xBD10, 0xBC10, 0xBC01, 0x4686, 0, 0x4718]
    for index, opcode in ((5, 0xD100), (12, 0xD000), (17, 0xD000)):
        words[index] = opcode | ((22 * 2 - (index * 2 + 4)) // 2 & 0xFF)
    if len(words) % 2:
        words.append(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, register, value in ((1, 4, 0x020241EA), (3, 3, MOVE),
                                   (6, 3, 0x09D45B55), (13, 3, 0x020243CC),
                                   (15, 2, 0x1007), (18, 3, 0x02024214),
                                   (19, 2, 0x09D0515E), (25, 3, 0x09D639E9)):
        offset = len(data) - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, 0x4800 | register << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[DISPATCH:DISPATCH + 4] != BEFORE
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW):
        raise RomError('Electro Shot requires the verified Meteor Beam dispatch')
    rom.authorize(DISPATCH, DISPATCH + 4, 'UE55 Electro Shot charge dispatch')


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        raw = rom.read(DISPATCH, 4)
        if raw == BEFORE:
            return []
        target = struct.unpack('<I', raw)[0] - GBA_BASE - 1
        desc = rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
        text = encode_text(DESCRIPTION)
        if (target % 4 or (target, target + len(entry())) not in rom.allocations
                or rom.read(target, len(entry())) != entry()
                or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
                or rom.read(ANIMATIONS + MOVE * 4, 4)
                != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]
                or (desc, desc + len(text)) not in rom.allocations
                or rom.read(desc, len(text)) != text):
            raise RomError('Electro Shot helper, move row, animation or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Electro Shot: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'electro_shot')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or source['fields'] != {'power': 130, 'accuracy': 100, 'pp': 10, 'priority': 0}
            or source['type_name'] != 'ELECTRIC' or source['category_name'] != 'SPECIAL'
            or source['reference_effect'] != 'EFFECT_TWO_TURNS_ATTACK'
            or rom.read(DISPATCH, 4) != BEFORE
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != NUMERIC_ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4) != baseline
            or project.adapter.get_record('moves', MOVE)['name'] != '电光束'):
        raise RomError('Electro Shot pinned numeric slot or native charge path differs')
    authorize(rom)
    with rom.transaction('Reuse Meteor Beam for Electro Shot'):
        target = dragonize._allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(target, entry())
        rom.write(DISPATCH, struct.pack('<I', GBA_BASE + target + 1))
        rom.write(manager.offset('stats') + MOVE * 12, ROW)
        rom.write(ANIMATIONS + MOVE * 4,
                  rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        text = encode_text(DESCRIPTION)
        desc = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(desc, text)
        rom.write_pointer(manager.offset('descriptions') + (MOVE - 1) * 4, desc)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'template': TEMPLATE, 'helper': target,
            'effect': 'Special Attack +1, charge unless rain or Power Herb', 'full_battle_verified': False}
