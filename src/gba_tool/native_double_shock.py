"""Reuse the native Burn Up script for Double Shock's type removal."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 979, 645
NUMERIC_ROW = bytes.fromhex('00780d640500000033000009')
ROW = bytes.fromhex('b9780d6405000000330d0009')
TEMPLATE_ROW = bytes.fromhex('b9820a6405000000320a0100')
DESCRIPTION = '需有电属性，击中后失去。'
# shortcut: use the existing default move animation until new animations are available.
EVIDENCE = ((0x1D04963, bytes.fromhex('2e354302025100839b001a9f2d0828b760d009')),
            (0x1D65FE4, bytes.fromhex('0c210a4a12884a4310b5094b9b18597a084b1878')))


def native_ok(rom):
    return (rom.sha256 == VERIFIED_SHA256
            and rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] == TEMPLATE_ROW
            and all(rom.read(at, len(data)) == data for at, data in EVIDENCE))


def recognize(rom, ident, row, animation):
    return (ident == MOVE and row == ROW and native_ok(rom)
            and animation == rom.source[ANIMATIONS + 4:ANIMATIONS + 8])


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        if manager.layout['count'] <= MOVE:
            return []
        row = rom.read(manager.offset('stats') + MOVE * 12, 12)
        description = rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
        baseline = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0] - GBA_BASE
        if row == NUMERIC_ROW and description == baseline:
            return []
        text = encode_text(DESCRIPTION)
        if (not recognize(rom, MOVE, row, rom.read(ANIMATIONS + MOVE * 4, 4))
                or (description, description + len(text)) not in rom.allocations
                or rom.read(description, len(text)) != text):
            raise RomError('Double Shock native script, move row or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Double Shock: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    pack = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'double_shock')
    at = manager.offset('stats') + MOVE * 12
    pointer = manager.offset('descriptions') + (MOVE - 1) * 4
    baseline = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0] - GBA_BASE
    if (not native_ok(rom) or manager.layout['count'] <= MOVE
            or pack['fields'] != {'power': 120, 'accuracy': 100, 'pp': 5, 'priority': 0}
            or pack['type_name'] != 'ELECTRIC' or pack['category_name'] != 'PHYSICAL'
            or pack['target'] != 'TARGET_SELECTED' or pack['reference_effect'] != 'EFFECT_FAIL_IF_NOT_ARG_TYPE'
            or project.adapter.get_record('moves', MOVE)['name'] != '电光双击'
            or rom.read(at, 12) != NUMERIC_ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(pointer) != baseline):
        raise RomError('Double Shock requires the pinned numeric slot and native Burn Up path')
    with rom.transaction('Reuse Burn Up for Double Shock'):
        text = encode_text(DESCRIPTION)
        text_at = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(text_at, text)
        rom.write(at, ROW)
        rom.write_pointer(pointer, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'template': TEMPLATE, 'description': text_at,
            'effect': 'electric type required and removed on successful hit', 'full_battle_verified': False}

