"""Reuse Stomping Tantrum's native failed-previous-move power calculation."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 1002, 661
HOOK = 0x1D5E614
BEFORE = bytes.fromhex('1c0ce6230f005b00')
NATIVE_BRANCH = bytes.fromhex('6b4b19686f4b1a7830235343cb1828335a78d20600d4abe0')
NUMERIC_ROW = bytes.fromhex('004b0a640a00000033000009')
TEMPLATE_ROW = bytes.fromhex('004b04640a00000033000000')
# shortcut: retain the numeric slot's default animation until dedicated art exists.
DESCRIPTION = '上次招式失败时，威力变为两倍。'


def entry():
    # Recreate the replaced instructions before returning to the original compare.
    words = (0x0c1c, 0xb401, 0x4809, 0x4285, 0xd106,
             0xbc01, 0x000f, 0xb401, 0x4807, 0x4686, 0xbc01, 0x4770,
             0xbc01, 0x23e6, 0x000f, 0x005b, 0xb401, 0x4804, 0x4686, 0xbc01, 0x4770,
             0x46c0)
    return struct.pack('<22H3I', *words, MOVE, 0x09d5ee2f, 0x09d5e61d)


def hook(target):
    return struct.pack('<HHI', 0x4c00, 0x4720, target | 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE:
        raise RomError('Temper Flare requires verified native power dispatch')
    rom.authorize(HOOK, HOOK + len(BEFORE), 'UE55 Temper Flare native power dispatch')
    from .native_fickle_beam import authorize as authorize_fickle
    authorize_fickle(rom)


def recognize(rom, ident, row, animation, descriptions):
    if (ident != MOVE or rom.sha256 != VERIFIED_SHA256 or row != NUMERIC_ROW
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or animation != struct.unpack_from('<I', rom.source, ANIMATIONS + 4)[0]
            or rom.read(0x1D5EE2E, len(NATIVE_BRANCH)) != NATIVE_BRANCH):
        return False
    raw = rom.read(HOOK, len(BEFORE))
    target = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
    text = rom.pointer(descriptions + (MOVE - 1) * 4)
    expected_text = encode_text(DESCRIPTION)
    actual, expected = rom.read(target, len(entry())), entry()
    from .native_fickle_beam import validate_extension
    extended = validate_extension(rom, target, descriptions)
    return (raw == hook(GBA_BASE + target)
            and (target, target + len(expected)) in rom.allocations
            and (expected[:8] + actual[8:] if extended else actual) == expected
            and (text, text + len(expected_text)) in rom.allocations
            and rom.read(text, len(expected_text)) == expected_text)


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        raw = rom.read(HOOK, len(BEFORE))
        if raw == BEFORE:
            return []
        row = rom.read(manager.offset('stats') + MOVE * 12, 12)
        animation = struct.unpack('<I', rom.read(ANIMATIONS + MOVE * 4, 4))[0]
        if not recognize(rom, MOVE, row, animation, manager.offset('descriptions')):
            raise RomError('Temper Flare helper or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Temper Flare: {error}'}]


def install(project):
    rom, manager, traits = project.rom, project.move_addition, project.native_move_traits
    row = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'temper_flare')
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or row['fields'] != {'power': 75, 'accuracy': 100, 'pp': 10, 'priority': 0}
            or row['type_name'] != 'FIRE' or row['category_name'] != 'PHYSICAL'
            or row['target'] != 'TARGET_SELECTED' or row['reference_effect'] != 'EFFECT_STOMPING_TANTRUM'
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or rom.read(HOOK, len(BEFORE)) != BEFORE or rom.read(0x1D5EE2E, len(NATIVE_BRANCH)) != NATIVE_BRANCH):
        raise RomError('Temper Flare pinned source or native power branch differs')
    at = manager.offset('stats') + MOVE * 12
    animation = ANIMATIONS + MOVE * 4
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    if (project.adapter.get_record('moves', MOVE)['name'] != '豁出去'
            or rom.read(at, 12) != NUMERIC_ROW
            or rom.read(animation, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4) != baseline
            or any(MOVE in entry['members'] for entry in traits.layout.values())):
        raise RomError('Temper Flare numeric slot is occupied or its native traits differ')
    authorize(rom)
    with rom.transaction('Reuse Stomping Tantrum for Temper Flare'):
        target = dragonize._allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(target, entry())
        rom.write(HOOK, hook(GBA_BASE + target))
        text = encode_text(DESCRIPTION)
        text_at = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(text_at, text)
        rom.write_pointer(manager.offset('descriptions') + (MOVE - 1) * 4, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'template': 1, 'power_effect_template': TEMPLATE, 'hook': HOOK, 'helper': target,
            'power': '75; doubled when previous move failed', 'full_battle_verified': False}
