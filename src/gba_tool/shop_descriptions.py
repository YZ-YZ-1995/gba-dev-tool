"""Fit item descriptions into the existing three-line mart window."""

import struct

from .adapters import decode_text, encode_text
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


# Text owners in the compact release. Shared descriptions are written once.
ROWS = (
    ((803,), 0xBE9944, '收集999枚后索财灵升级时会进化。',
     '集齐999枚后{换行}索财灵升级时{换行}进化。'),
    ((810, 811), 0xB92F88, '让熊徒弟进化，沿用进化石使用流程。',
     '可让熊徒弟进化。{换行}用法同进化石。'),
    ((813,), 0x127D854, '劈斩司令击倒3只携带此物的同类后升级进化。',
     '劈斩司令击倒3只{换行}带此物的同类后{换行}升级进化。'),
    ((833,), 0x11ABD70, '古代活性或夸克充能未获场地加成时消耗，维持最高能力加成至换下。',
     '无场地加成时消耗{换行}激活特性，提升{换行}最高能力至换下。'),
    ((834,), 0xF5D080, '保护特性，防止被更改、压制或忽略。',
     '防止特性被更改、{换行}压制或忽略。'),
    ((835,), 0x15DC2C0, '防止受到其他宝可梦降低能力。',
     '防止其他宝可梦{换行}降低能力。'),
    ((836,), 0xBCA5E8, '对手成功提高能力时，仅一次复制该次整组能力提升。',
     '对手能力提高时，{换行}一次性复制本次{换行}全部能力提升。'),
    ((837,), 0x157E268, '拳类招式威力提高，且不会接触。',
     '拳类招式增威，{换行}且不接触。'),
    ((838,), 0xD3DF54, '防止受到招式的追加效果。',
     '防止招式的{换行}追加效果。'),
    ((839,), 0x15DC2DC, '部分连续招式打出四到五次。',
     '部分连续招式{换行}打四到五次。'),
    ((843,), 0x38238C, '高档货的斯魔茶使用后会进化。',
     '高档货的斯魔茶{换行}用后会进化。'),
    ((845, 846, 847), 0x11BB328, 'Ogerpon携带时改变属性和特性，棘藤棒的属性随面具变化。',
     'Ogerpon携带后{换行}改变属性和特性，{换行}棘藤棒变同属性。'),
    ((856,), 0x153F3F4, '让宝可梦的全部努力值归零。',
     '让宝可梦全部{换行}努力值归零。'),
)

# The two runtime directories also retain pointers to their text allocation.
DIRECTORY_CELLS = {833: 0x1175FFC, 845: 0x123967C}
BERRY_ROWS = ((762, 141, 0x581191), (763, 142, 0x5811C6), (765, 715, 0x1553671))
PLACEHOLDER = 0x57FEA0
BY_ITEM = {item: (start, original, replacement)
           for items, start, original, replacement in ROWS for item in items}


def _padded(replacement, size):
    payload = encode_text(replacement)
    if len(payload) > size:
        raise RomError('Reflowed item description does not fit its text allocation')
    return payload.ljust(size, b'\xff')


def matches_replacement(rom, item, start, original):
    """Only the reviewed replacement at the original owned address is accepted."""
    reviewed = BY_ITEM.get(item)
    if reviewed is None:
        return False
    address, old, replacement = reviewed
    return (start == address and original == encode_text(old)
            and (start, start + len(original)) in rom.allocations
            and rom.read(start, len(original)) == _padded(replacement, len(original)))


def matches_owned(rom, item, start, original):
    return ((start, start + len(original)) in rom.allocations
            and (rom.read(start, len(original)) == original
                 or matches_replacement(rom, item, start, original)))


def _incoming(payload, start):
    for mirror in (GBA_BASE, 0x0A000000, 0x0C000000):
        target = struct.pack('<I', mirror + start)
        offset = payload.find(target)
        while offset >= 0:
            yield offset
            offset = payload.find(target, offset + 1)


def _item_cell(table, item):
    return table + 44 * item + 20


def install(project):
    """Reflow the reviewed item text in place and reuse three stock berry texts."""
    from .item_numbering import is_compact

    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or not is_compact(rom):
        raise RomError('Reflowed item text requires the verified compact item layout')
    table = project.item_addition.offset
    payload = rom.data
    changes = []
    for items, start, original, replacement in ROWS:
        before = encode_text(original)
        if (start, start + len(before)) not in rom.allocations or rom.read(start, len(before)) != before:
            raise RomError(f'Original item text or allocation differs for item {items[0]}')
        consumers = {_item_cell(table, item) for item in items}
        directory = DIRECTORY_CELLS.get(items[0])
        if directory is not None:
            consumers.add(directory)
        if set(_incoming(payload, start)) != consumers or any(rom.pointer(at) != start for at in consumers):
            raise RomError(f'Item description has a different pointer owner for item {items[0]}')
        changes.append((start, _padded(replacement, len(before))))

    for item, original, start in BERRY_ROWS:
        cell = _item_cell(table, item)
        source_cell = _item_cell(table, original)
        item_info, source_info = (rom.read(at - 20, 20) for at in (cell, source_cell))
        if (decode_text(item_info[:14]) != decode_text(source_info[:14])
                or item_info[18:20] != source_info[18:20]
                or rom.pointer(cell) != PLACEHOLDER or rom.pointer(source_cell) != start):
            raise RomError(f'Competitive berry item or stock description differs for {item}')
        description_end = rom.source.find(b'\xff', start, start + 64)
        if (description_end < 0 or rom.read(start, description_end + 1 - start)
                != rom.source[start:description_end + 1]):
            raise RomError(f'Stock berry description differs for item {item}')
        changes.append((cell, struct.pack('<I', GBA_BASE + start)))

    with rom.transaction('Fit item descriptions into the native shop window'):
        for start, raw in changes:
            rom.write(start, raw)

    return {'reflowed_items': sorted(BY_ITEM), 'text_blocks': len(ROWS),
            'stock_berry_descriptions': [item for item, _, _ in BERRY_ROWS], 'allocated_bytes': 0}
