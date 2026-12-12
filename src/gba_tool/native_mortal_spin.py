"""Reuse Rapid Spin's cleanup and the native poisoning battle command."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE, EFFECT = 953, 229, 213
EFFECT_POINTER = 0x1D04548 + EFFECT * 4
BEFORE = bytes.fromhex('d065d009')
NUMERIC_ROW = bytes.fromhex('001e03640f00000033000009')
ROW = bytes.fromhex('d51e03640f64080033080009')
TEMPLATE_ROW = bytes.fromhex('713200642864000033130009')
COMMON_AT = 0x1D060B6
COMMON = bytes.fromhex('00015e8a2d0800000203289864d009040507090a0e5c003a0b000c000d1240000f1240001519000000000000284e8a2d08')
BRANCH_AT = 0x1D06498
BRANCH = bytes.fromhex('83b100fe023f04a864d00928c560d009')
SPIN = bytes.fromhex('2e354302020f')
PREFIX = bytes.fromhex('8319008391000800')
DESCRIPTION = '使对手中毒，清除我方陷阱。'
# shortcut: reuse one redundant native Sheer Force entry until the list can grow.


def script_at(offset):
    common = COMMON.replace(bytes.fromhex('151900'), bytes.fromhex('15') + SPIN + bytes.fromhex('1900'))
    if len(common) != len(COMMON) + len(SPIN):
        raise RomError('Mortal Spin post-hit command differs')
    data = bytearray(PREFIX + common)
    source = struct.pack('<I', GBA_BASE + BRANCH_AT)
    if data.count(source) != 1:
        raise RomError('Mortal Spin native branch differs')
    data = data.replace(source, struct.pack('<I', GBA_BASE + offset + len(data)))
    branch = BRANCH.replace(struct.pack('<I', GBA_BASE + 0x1D060C5),
                            struct.pack('<I', GBA_BASE + offset + len(PREFIX) + 0x1D060C5 - COMMON_AT))
    return bytes(data + branch)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[EFFECT_POINTER:EFFECT_POINTER + 4] != BEFORE
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or rom.source[COMMON_AT:COMMON_AT + len(COMMON)] != COMMON
            or rom.source[BRANCH_AT:BRANCH_AT + len(BRANCH)] != BRANCH
            or rom.source[0x1D0524B:0x1D05251] != SPIN):
        raise RomError('Mortal Spin requires the pinned native Rapid Spin and poison scripts')
    if not rom._writable(EFFECT_POINTER, EFFECT_POINTER + 4):
        rom.authorize(EFFECT_POINTER, EFFECT_POINTER + 4, 'UE55 Mortal Spin native effect pointer')


def recognize(rom, ident, row, animation):
    if (rom.sha256 != VERIFIED_SHA256 or ident != MOVE or row != ROW
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or rom.read(0x1D0524B, len(SPIN)) != SPIN
            or animation != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]
            or rom.read(EFFECT_POINTER, 4) == BEFORE):
        return False
    at = rom.pointer(EFFECT_POINTER)
    code = script_at(at)
    return ((at, at + len(code)) in rom.allocations and rom.read(at, len(code)) == code
            and rom.read(COMMON_AT, len(COMMON)) == COMMON and rom.read(BRANCH_AT, len(BRANCH)) == BRANCH)


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        if rom.read(EFFECT_POINTER, 4) == BEFORE:
            return []
        if not manager.active or manager.layout['count'] <= MOVE:
            raise RomError('Mortal Spin effect has no allocated move')
        desc = rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
        text = encode_text(DESCRIPTION)
        if (not recognize(rom, MOVE, rom.read(manager.offset('stats') + MOVE * 12, 12),
                          rom.read(ANIMATIONS + MOVE * 4, 4))
                or (desc, desc + len(text)) not in rom.allocations or rom.read(desc, len(text)) != text
                or MOVE not in project.native_move_traits.layout['sheer_force']['members']
                or any(rom.read(manager.offset('stats') + i * 12, 1)[0] == EFFECT
                       for i in range(manager.layout['count']) if i != MOVE)):
            raise RomError('Mortal Spin native script, move row or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Mortal Spin: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    pack = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'mortal_spin')
    at = manager.offset('stats') + MOVE * 12
    desc = manager.offset('descriptions') + (MOVE - 1) * 4
    baseline = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0] - GBA_BASE
    trait = project.native_move_traits.layout['sheer_force']
    authorize(rom)
    if (manager.layout['count'] <= MOVE or pack['fields'] != {'power': 30, 'accuracy': 100, 'pp': 15, 'priority': 0}
            or pack['type_name'] != 'POISON' or pack['category_name'] != 'PHYSICAL'
            or pack['target'] != 'TARGET_BOTH' or pack['reference_effect'] != 'EFFECT_RAPID_SPIN'
            or project.adapter.get_record('moves', MOVE)['name'] != '晶光转转'
            or rom.read(EFFECT_POINTER, 4) != BEFORE or rom.read(at, 12) != NUMERIC_ROW
            or rom.read(COMMON_AT, len(COMMON)) != COMMON or rom.read(BRANCH_AT, len(BRANCH)) != BRANCH
            or rom.pointer(desc) != baseline
            or trait['members'][171] != 906 or trait['members'][186] != 906
            or MOVE in trait['members']
            or not any(a <= trait['offset'] and trait['offset'] + (len(trait['members']) + 1) * 2 <= b
                       for a, b in rom.allocations)
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or any(rom.read(manager.offset('stats') + i * 12, 1)[0] == EFFECT
                   for i in range(manager.layout['count']))):
        raise RomError('Mortal Spin requires its pinned numeric slot and untouched native paths')
    with rom.transaction('Reuse Rapid Spin and poison for Mortal Spin'):
        script = dragonize._allocate_best(rom, len(script_at(0)), 0, len(rom.data))
        rom.write(script, script_at(script))
        rom.write_pointer(EFFECT_POINTER, script)
        rom.write(at, ROW)
        rom.write(trait['offset'] + 186 * 2, struct.pack('<H', MOVE))
        rom.write(ANIMATIONS + MOVE * 4, rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        text = encode_text(DESCRIPTION)
        text_at = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(text_at, text)
        rom.write_pointer(desc, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'script': script, 'description': text_at,
            'limitations': ['borrowed animation']}
