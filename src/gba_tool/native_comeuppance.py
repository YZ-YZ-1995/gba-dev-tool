"""Give Comeuppance the existing Metal Burst retaliation path."""
import struct

from . import dragonize, gen9
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE, HOOK = 981, 368, 0x1D64948
BEFORE = bytes.fromhex('b8225200934204d00020442b')
TEMPLATE_ROW = bytes.fromhex('2c0008640a0001fb00000009')
NUMERIC_ROW = bytes.fromhex('000111640a00000033000009')
ROW = bytes.fromhex('2c0111640a00010003000009')
# shortcut: borrow Metal Burst's animation and description until bespoke assets exist.


def entry():
    words = (0xbc08, 0x22b8, 0x0052, 0x4293, 0xd006, 0x4a04, 0x4293,
             0xd003, 0x2000, 0x2b44, 0x4a02, 0x4710, 0x4a02, 0x4710)
    return struct.pack('<14H3I', *words, MOVE, 0x09d64955, 0x09d6495b)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW):
        raise RomError('Comeuppance requires the verified Metal Burst branch')
    rom.authorize(HOOK, HOOK + len(BEFORE), 'UE55 Comeuppance retaliation branch')


def recognize(rom, ident, row, animation):
    raw = rom.read(HOOK, len(BEFORE))
    if ident != MOVE or row != ROW or raw == BEFORE or animation != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]:
        return False
    at = struct.unpack('<I', raw[8:])[0] - GBA_BASE - 1
    return (raw == dragonize.veneer(GBA_BASE + at) and (at, at + len(entry())) in rom.allocations
            and rom.read(at, len(entry())) == entry())


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        if rom.read(HOOK, len(BEFORE)) == BEFORE:
            return []
        row = rom.read(manager.offset('stats') + MOVE * 12, 12)
        if (not recognize(rom, MOVE, row, rom.read(ANIMATIONS + MOVE * 4, 4))
                or rom.read(manager.offset('descriptions') + (MOVE - 1) * 4, 4)
                != rom.source[DESCRIPTIONS + (TEMPLATE - 1) * 4:DESCRIPTIONS + TEMPLATE * 4]):
            raise RomError('Comeuppance code, move row, animation or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Comeuppance: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'comeuppance')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    authorize(rom)
    if (manager.layout['count'] <= MOVE or source['fields'] != {'power': 1, 'accuracy': 100, 'pp': 10, 'priority': 0}
            or source['type_name'] != 'DARK' or source['category_name'] != 'PHYSICAL'
            or source['target'] != 'TARGET_DEPENDS' or source['reference_effect'] != 'EFFECT_REFLECT_DAMAGE'
            or rom.read(HOOK, len(BEFORE)) != BEFORE
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != NUMERIC_ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4) != baseline
            or project.adapter.get_record('moves', MOVE)['name'] != '复仇'):
        raise RomError('Comeuppance pinned numeric slot or native branch differs')
    with rom.transaction('Reuse Metal Burst for Comeuppance'):
        at = dragonize._allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(at, entry())
        rom.write(HOOK, dragonize.veneer(GBA_BASE + at))
        rom.write(manager.offset('stats') + MOVE * 12, ROW)
        rom.write(ANIMATIONS + MOVE * 4,
                  rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        rom.write(manager.offset('descriptions') + (MOVE - 1) * 4,
                  rom.source[DESCRIPTIONS + (TEMPLATE - 1) * 4:DESCRIPTIONS + TEMPLATE * 4])
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'template': TEMPLATE, 'helper': at, 'full_battle_verified': False}
