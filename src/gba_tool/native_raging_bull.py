"""Reuse Brick Break's screen-removal script for base-form Raging Bull."""

from . import gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 960, 280
TEMPLATE_ROW = bytes.fromhex('824b01640f00000033000009')
NUMERIC_ROW = bytes.fromhex('005a00640a00000033000009')
ROW = bytes.fromhex('825a00640a00000033000009')
DESCRIPTION = '还可以破坏光墙和反射壁等。'
# shortcut: base-form Normal type only; add Tauros form-dependent types with its forms.
# shortcut: borrow Brick Break's animation until a dedicated animation exists.


def valid_description(rom, index, row, start, end):
    """Accept only the verified Brick Break description suffix for this move."""
    if (index != MOVE or rom.sha256 != VERIFIED_SHA256 or row != ROW
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4)
            != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]):
        return False
    source = int.from_bytes(rom.source[DESCRIPTIONS + (TEMPLATE - 1) * 4:DESCRIPTIONS + TEMPLATE * 4], 'little') - GBA_BASE
    text = encode_text(DESCRIPTION)
    offset = rom.source[source:source + 128].find(text)
    return (offset >= 0 and start == source + offset and end == start + len(text)
            and rom.read(start, len(text)) == text)


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'raging_bull')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    desc_start = int.from_bytes(rom.source[DESCRIPTIONS + (TEMPLATE - 1) * 4:DESCRIPTIONS + TEMPLATE * 4], 'little') - GBA_BASE
    text = encode_text(DESCRIPTION)
    offset = rom.source[desc_start:desc_start + 128].find(text)
    stat = manager.offset('stats') + MOVE * 12
    anim = ANIMATIONS + MOVE * 4
    pointer = manager.offset('descriptions') + (MOVE - 1) * 4
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or source['fields'] != {'power': 90, 'accuracy': 100, 'pp': 10, 'priority': 0}
            or source['type_name'] != 'NORMAL' or source['category_name'] != 'PHYSICAL'
            or source['target'] != 'TARGET_SELECTED' or source['reference_effect'] != 'EFFECT_RAGING_BULL'
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != TEMPLATE_ROW
            or offset < 0 or rom.read(desc_start + offset, len(text)) != text
            or project.adapter.get_record('moves', MOVE)['name'] != '怒牛'
            or rom.read(stat, 12) != NUMERIC_ROW
            or rom.read(anim, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(pointer) != baseline
            or any(MOVE in entry['members'] for entry in project.native_move_traits.layout.values())):
        raise RomError('Raging Bull pinned numeric slot or native source differs')
    with rom.transaction('Reuse Brick Break for base-form Raging Bull'):
        rom.write(stat, ROW)
        rom.write(anim, rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        rom.write_pointer(pointer, desc_start + offset)
        if (rom.read(stat, 12) != ROW or manager.template_for(MOVE) != TEMPLATE
                or project.adapter.get_record('moves', MOVE)['description'] != DESCRIPTION):
            raise RomError('Raging Bull native template verification failed')
    return {'move': MOVE, 'template': TEMPLATE, 'type': 'NORMAL',
            'limitations': ['form-dependent type is not implemented', 'borrowed animation']}
