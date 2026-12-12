"""Combine native confusion and High Jump Kick's crash-damage script."""

from . import gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE, EFFECT = 940, 136, 17
EFFECT_POINTER = 0x1D04548 + EFFECT * 4
BEFORE = bytes.fromhex('285ed009')
SCRIPT = bytes.fromhex('839100000128735dd009')
CONFUSION_SCRIPT = bytes.fromhex('839100000128b660d009')
CRASH_SCRIPT = bytes.fromhex('00018f5dd00900000204050529047c420202298f5dd00928ae60d009')
TEMPLATE_ROW = bytes.fromhex('1482015a0a00000033000009')
NUMERIC_ROW = bytes.fromhex('0078015a0a00000033000009')
ROW = bytes.fromhex('1178015a0a1e000033000009')
# shortcut: borrow High Jump Kick's animation until dedicated art exists.
DESCRIPTION = '用脚跟攻击，有时会使对手混乱。未命中时自己受伤。'


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[EFFECT_POINTER:EFFECT_POINTER + 4] != BEFORE
            or rom.source[0x1D05F36:0x1D05F40] != CONFUSION_SCRIPT
            or rom.source[0x1D05D73:0x1D05D73 + len(CRASH_SCRIPT)] != CRASH_SCRIPT):
        raise RomError('Axe Kick requires the verified native confusion and crash scripts')
    rom.authorize(EFFECT_POINTER, EFFECT_POINTER + 4, 'UE55 Axe Kick native effect pointer')


def recognize(rom, ident, row, animation):
    if ident != MOVE or row != ROW or animation != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]:
        return False
    at = rom.pointer(EFFECT_POINTER)
    return ((at, at + len(SCRIPT)) in rom.allocations and rom.read(at, len(SCRIPT)) == SCRIPT
            and rom.read(0x1D05F36, len(CONFUSION_SCRIPT)) == CONFUSION_SCRIPT
            and rom.read(0x1D05D73, len(CRASH_SCRIPT)) == CRASH_SCRIPT)


def validate(project):
    rom, manager = project.rom, project.move_addition
    if not manager.active or manager.layout['count'] <= MOVE:
        return [] if rom.read(EFFECT_POINTER, 4) == BEFORE else [
            {'severity': 'error', 'message': 'Axe Kick effect pointer has no allocated move'}]
    row = rom.read(manager.offset('stats') + MOVE * 12, 12)
    if rom.read(EFFECT_POINTER, 4) == BEFORE:
        return [] if row != ROW else [{'severity': 'error', 'message': 'Axe Kick effect pointer is missing'}]
    if (not recognize(rom, MOVE, row, rom.read(ANIMATIONS + MOVE * 4, 4))
            or MOVE not in project.native_move_traits.layout['sheer_force']['members']
            or any(rom.read(manager.offset('stats') + i * 12, 1)[0] == EFFECT
                   for i in range(manager.layout['count']) if i != MOVE)):
        return [{'severity': 'error', 'message': 'Axe Kick row or animation differs'}]
    return []


def install(project):
    rom, manager, traits = project.rom, project.move_addition, project.native_move_traits
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'axe_kick')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    authorize(rom)
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or source['fields'] != {'power': 120, 'accuracy': 90, 'pp': 10, 'priority': 0}
            or source['type_name'] != 'FIGHTING' or source['target'] != 'TARGET_SELECTED'
            or source['category_name'] != 'PHYSICAL' or source['reference_effect'] != 'EFFECT_RECOIL_IF_MISS'
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != NUMERIC_ROW
            or rom.read(EFFECT_POINTER, 4) != BEFORE
            or rom.read(0x1D05F36, len(CONFUSION_SCRIPT)) != CONFUSION_SCRIPT
            or rom.read(0x1D05D73, len(CRASH_SCRIPT)) != CRASH_SCRIPT
            or any(rom.read(manager.offset('stats') + i * 12, 1)[0] == EFFECT
                   for i in range(manager.layout['count']))
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4) != baseline
            or project.adapter.get_record('moves', MOVE)['name'] != '下压踢'
            or any(MOVE in entry['members'] for entry in traits.layout.values())):
        raise RomError('Axe Kick pinned numeric slot or native template differs')
    encode_text(DESCRIPTION)
    with rom.transaction('Reuse High Jump Kick crash damage for Axe Kick'):
        traits.extend({'sheer_force': [MOVE]})
        script = rom.allocate(len(SCRIPT))
        rom.write(script, SCRIPT)
        rom.write_pointer(EFFECT_POINTER, script)
        rom.write(manager.offset('stats') + MOVE * 12, ROW)
        rom.write(ANIMATIONS + MOVE * 4,
                  rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        project.adapter.update_record('moves', MOVE, {'description': DESCRIPTION})
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'template': TEMPLATE, 'effect': 'crash damage on miss; 30% confusion',
            'script': script, 'full_battle_verified': False}
