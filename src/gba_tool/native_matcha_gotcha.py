"""Combine the native drain and secondary burn scripts for Matcha Gotcha."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE, EFFECT = 989, 202, 212
EFFECT_POINTER = 0x1D04548 + EFFECT * 4
BEFORE = bytes.fromhex('7265d009')
ORIGINAL_AT = 0x1D05CB1
ORIGINAL = bytes.fromhex(
    '00015e8a2d080000020304050607090a0e5c003a0b000c000d1240000f124000'
    '883580420202000100001e00400001ef5cd0092e374302020028f75cd00980002e'
    '37430202010b010c0129047c420202010e5dd00913fcc85c081240001901000000'
    '000019000000000000284e8a2d08')
ROW = bytes.fromhex('d4500c5a0f14080012320109')
NUMERIC_ROWS = (bytes.fromhex('00500c5a0f00000033000109'),
                bytes.fromhex('00500c5a0f00000032000109'))
TEMPLATE_ROW = bytes.fromhex('184b0c640a00000012320109')
DESCRIPTION = '回复伤害的一半体力，有时使对手灼伤。'
# shortcut: borrow Giga Drain's animation; add thawing and other move interactions later.


def script_at(offset):
    insertion = 0x1D05CD1 - ORIGINAL_AT
    result = bytearray(ORIGINAL[:insertion] + bytes.fromhex('839100100015') + ORIGINAL[insertion:])
    for target in (0x1D05CEF, 0x1D05CF7, 0x1D05D0E):
        old = struct.pack('<I', GBA_BASE + target)
        if result.count(old) != 1:
            raise RomError('Matcha Gotcha source script references differ')
        result = result.replace(old, struct.pack('<I', GBA_BASE + offset + target - ORIGINAL_AT + 6))
    return bytes(result)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[EFFECT_POINTER:EFFECT_POINTER + 4] != BEFORE
            or rom.source[ORIGINAL_AT:ORIGINAL_AT + len(ORIGINAL)] != ORIGINAL
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW):
        raise RomError('Matcha Gotcha requires the pinned native drain script')
    if not rom._writable(EFFECT_POINTER, EFFECT_POINTER + 4):
        rom.authorize(EFFECT_POINTER, EFFECT_POINTER + 4, 'UE55 Matcha Gotcha native effect pointer')


def recognize(rom, ident, row, animation):
    if (ident != MOVE or row != ROW or animation != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]
            or rom.read(EFFECT_POINTER, 4) == BEFORE):
        return False
    at = rom.pointer(EFFECT_POINTER)
    code = script_at(at)
    return (rom.read(ORIGINAL_AT, len(ORIGINAL)) == ORIGINAL
            and (at, at + len(code)) in rom.allocations and rom.read(at, len(code)) == code)


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        if rom.read(EFFECT_POINTER, 4) == BEFORE:
            return []
        if not manager.active or manager.layout['count'] <= MOVE:
            raise RomError('Matcha Gotcha effect pointer has no allocated move')
        row = rom.read(manager.offset('stats') + MOVE * 12, 12)
        desc = rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
        text = encode_text(DESCRIPTION)
        if (not recognize(rom, MOVE, row, rom.read(ANIMATIONS + MOVE * 4, 4))
                or (desc, desc + len(text)) not in rom.allocations or rom.read(desc, len(text)) != text
                or MOVE not in project.native_move_traits.layout['sheer_force']['members']
                or any(rom.read(manager.offset('stats') + i * 12, 1)[0] == EFFECT
                       for i in range(manager.layout['count']) if i != MOVE)):
            raise RomError('Matcha Gotcha script, move row or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Matcha Gotcha: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'matcha_gotcha')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    at = manager.offset('stats') + MOVE * 12
    desc = manager.offset('descriptions') + (MOVE - 1) * 4
    authorize(rom)
    if (manager.layout['count'] <= MOVE or source['fields'] != {'power': 80, 'accuracy': 90, 'pp': 15, 'priority': 0}
            or source['type_name'] != 'GRASS' or source['category_name'] != 'SPECIAL'
            or source['target'] != 'TARGET_BOTH' or source['reference_effect'] != 'EFFECT_HIT'
            or rom.read(EFFECT_POINTER, 4) != BEFORE or rom.read(ORIGINAL_AT, len(ORIGINAL)) != ORIGINAL
            or rom.read(at, 12) not in NUMERIC_ROWS or rom.pointer(desc) != baseline
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or any(rom.read(manager.offset('stats') + i * 12, 1)[0] == EFFECT
                   for i in range(manager.layout['count']))):
        raise RomError('Matcha Gotcha pinned numeric slot or native script differs')
    with rom.transaction('Reuse native drain and burn for Matcha Gotcha'):
        project.native_move_traits.extend({'sheer_force': [MOVE]})
        script = dragonize._allocate_best(rom, len(script_at(0)), 0, len(rom.data))
        rom.write(script, script_at(script))
        rom.write_pointer(EFFECT_POINTER, script)
        rom.write(at, ROW)
        rom.write(ANIMATIONS + MOVE * 4, rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        text = encode_text(DESCRIPTION)
        text_at = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(text_at, text)
        rom.write_pointer(desc, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'script': script, 'description': text_at,
            'limitations': ['user thawing not implemented', 'borrowed animation']}
