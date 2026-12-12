"""Correct contact flags inherited from Pound in numeric-only Gen 9 moves."""

import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


# Pinned upstream move definitions omit makesContact for these moves.
ROWS = (
    (938, '太晶爆发', '005000640a00000033000109'),
    (939, '线阱', '000006000a00000433000209'),
    (941, '扫墓', '003207640a00000033000009'),
    (943, '上菜', '005010640a00000033000009'),
    (945, '辣椒精华', '00000c000f00000033000209'),
    (950, '复生祈祷', '000000000100000033000209'),
    (951, '盐腌', '002805640f00000033000009'),
    (954, '描绘', '000000640a00000033000209'),
    (955, '甩肉', '000000000a00000033000209'),
    (961, '淘金潮', '0078085f0500000033000109'),
    (963, '水蒸气', '00500b640f00000033000109'),
    (967, '断尾', '000000000a00000033000209'),
    (968, '冷笑话', '00000f000a00000033000209'),
    (969, '大扫除', '000000000a00000033000209'),
    (970, '雪景', '00000f000500000033000209'),
    (980, '巨力锤', '00a008640500000033000009'),
    (988, '血月', '008200640500000033000109'),
    (989, '刷刷茶炮', '00500c5a0f00000033000109'),
    (990, '糖浆炸弹', '003c0c5a0a00000033000109'),
    (992, '电光束', '00820d640a00000033000109'),
    (993, '晶光星群', '007800640500000033000109'),
    (994, '随机光', '005010640500000033000109'),
    (995, '火焰守护', '00000a000a00000433000209'),
    (1000, '龙声鼓舞', '000010000f00000033000209'),
    (1001, '魅诱之声', '005017640a00000033000109'),
    (1004, '精神噪音', '004b0e640a00000033000109'),
)


def install(project):
    rom, manager = project.rom, project.move_addition
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256
            or not manager.active or manager.layout['count'] <= ROWS[-1][0]):
        raise RomError('Contact corrections require the verified ROM, move data and expanded table')
    base = manager.offset('stats')
    for ident, name, raw in ROWS:
        if (project.adapter.get_record('moves', ident)['name'] != name
                or rom.read(base + 12 * ident, 12) != bytes.fromhex(raw)):
            raise RomError(f'Contact correction requires the pinned numeric-only row: {name}')
    with rom.transaction('Correct Gen 9 move contact flags'):
        for ident, _, raw in ROWS:
            rom.write(base + 12 * ident + 8, bytes([bytes.fromhex(raw)[8] & ~1]))
        if any(rom.read(base + 12 * ident + 8, 1)[0] & 1 for ident, _, _ in ROWS):
            raise RomError('Contact flag readback differs')
    return [ident for ident, _, _ in ROWS]
