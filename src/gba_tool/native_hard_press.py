"""Reuse the native target-HP power calculation for Hard Press."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, HOOK = 999, 0x1D5E600
BEFORE = bytes.fromhex('f7b516000c224243b34b9b18')
ROW = bytes.fromhex('006408640a00000033000009')
DESCRIPTION = '对手剩余体力越多，招式威力越大。'
EVIDENCE = ((0x1D5EB1E, bytes.fromhex('582378207343594ad618338db18d5843d9f792fa')),
            (0x1D5EC8C, bytes.fromhex('84400202')),
            (0x1D38056, bytes.fromhex('1e4b1847')))


def entry():
    # The division is rounded to nearest, with ties rounded down.
    words = [0xbc08, 0xb5f7, 0x0016, 0, 0x4298, 0xd009,
             0x220c, 0x4342, 0, 0x681b, 0x189b,
             0xb401, 0, 0x4686, 0xbc01, 0x4770,
             0x2358, 0x4373, 0, 0x18d6, 0x8d33, 0x8db1,
             0x20c8, 0x4358, 0x1840, 0x3801, 0x0049,
             0, 0, 0x2401, 0x2800, 0xd001, 0x0404, 0x0c24,
             0, 0x4718, 0, 0x4718]
    literals = [MOVE, 0x09d5e8d8, 0x09d5e60d, 0x02024084,
                0x09d5ef9f, 0x09d38057]
    for ins, lit, reg in ((3, 0, 3), (8, 1, 3), (12, 2, 0),
                          (18, 3, 2), (34, 4, 3), (36, 5, 3)):
        offset = 76 + lit * 4 - ((ins * 2 + 4) & ~3)
        words[ins] = 0x4800 | (reg << 8) | (offset // 4)
    # Call the local divider thunk; its BX preserves BL's return address.
    words[27], words[28] = 0xf000, 0xf807
    return struct.pack('<38H6I', *words, *literals)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE
            or any(rom.source[at:at + len(data)] != data for at, data in EVIDENCE)):
        raise RomError('Hard Press requires verified native power calculation')
    rom.authorize(HOOK, HOOK + len(BEFORE), 'UE55 Hard Press power calculation')


def validate(project):
    rom = project.rom
    try:
        raw = rom.read(HOOK, len(BEFORE))
        if raw == BEFORE:
            return []
        target = struct.unpack('<I', raw[8:])[0] - GBA_BASE - 1
        text = rom.pointer(project.move_addition.offset('descriptions') + (MOVE - 1) * 4)
        expected = encode_text(DESCRIPTION)
        if (raw != dragonize.veneer(GBA_BASE + target)
                or any(rom.read(at, len(data)) != data for at, data in EVIDENCE)
                or (target, target + len(entry())) not in rom.allocations
                or rom.read(target, len(entry())) != entry()
                or rom.read(project.move_addition.offset('stats') + MOVE * 12, 12) != ROW
                or (text, text + len(expected)) not in rom.allocations
                or rom.read(text, len(expected)) != expected):
            raise RomError('Hard Press code, move row or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Hard Press: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    row = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'hard_press')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or row['fields'] != {'power': 100, 'accuracy': 100, 'pp': 10, 'priority': 0}
            or row['type_name'] != 'STEEL' or row['category_name'] != 'PHYSICAL'
            or row['reference_effect'] != 'EFFECT_POWER_BASED_ON_TARGET_HP'
            or rom.read(HOOK, len(BEFORE)) != BEFORE
            or any(rom.read(at, len(data)) != data for at, data in EVIDENCE)
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4) != baseline
            or project.adapter.get_record('moves', MOVE)['name'] != '硬压'):
        raise RomError('Hard Press pinned numeric slot or native power path differs')
    authorize(rom)
    with rom.transaction('Reuse target HP power calculation for Hard Press'):
        target = dragonize._allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(target, entry())
        rom.write(HOOK, dragonize.veneer(GBA_BASE + target))
        description = encode_text(DESCRIPTION)
        text = dragonize._allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(text, description)
        rom.write_pointer(manager.offset('descriptions') + (MOVE - 1) * 4, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'helper': target, 'power': '1–100 based on target HP',
            'full_battle_verified': False}
