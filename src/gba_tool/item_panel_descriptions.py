"""Keep the remaining wide item text within the native bag and mart panels."""

from .adapters import encode_text
from .item_numbering import is_compact
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import _incoming, _item_cell


# Item, owned text address and size, other pointer owner, legacy and fitted text.
ROWS = {
    772: (0xF54240, 34, 0x37F90E, '让持有它的米立龙在战斗中超级进化。',
          '米立龙携带后{换行}可在战斗中{换行}超级进化。'),
    779: (0x15294B4, 56, None, '骑拉帝纳携带后变为起源形态，{换行}提升幽灵和龙属性的招式威力。',
          '骑拉帝纳携带后{换行}变为起源形态。{换行}幽灵和龙招式增威'),
    807: (0x123A4B4, 54, 0x12F5390, '让阿勃梭鲁在战斗中{换行}超级进化为Z形态。',
          '让阿勃梭鲁{换行}战斗时超级进化为{换行}Z形态。'),
    808: (0x1248D74, 54, 0x12F5394, '让烈咬陆鲨在战斗中{换行}超级进化为Z形态。',
          '让烈咬陆鲨{换行}战斗时超级进化为{换行}Z形态。'),
    809: (0x1265200, 54, 0x12F5398, '让路卡利欧在战斗中{换行}超级进化为Z形态。',
          '让路卡利欧{换行}战斗时超级进化为{换行}Z形态。'),
}


def matches_replacement(rom, item, start, original):
    row = ROWS.get(item)
    if row is None:
        return False
    address, size, _, old, replacement = row
    return (start == address and original == encode_text(old, size)
            and (start, start + size) in rom.allocations
            and rom.read(start, size) == encode_text(replacement, size))


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or not is_compact(rom):
        raise RomError('Fitted panel text requires the verified compact item table')
    table, payload = project.item_addition.offset, rom.data
    changes = []
    for item, (start, size, directory, old, replacement) in ROWS.items():
        sources = {_item_cell(table, item)}
        if directory is not None:
            sources.add(directory)
        if ((start, start + size) not in rom.allocations or rom.read(start, size) != encode_text(old, size)
                or set(_incoming(payload, start)) != sources or any(rom.pointer(site) != start for site in sources)):
            raise RomError(f'Existing item panel text owner differs for item {item}')
        changes.append((start, encode_text(replacement, size)))
    with rom.transaction('Fit large item descriptions into the native bag and shop panels'):
        for start, replacement in changes:
            rom.write(start, replacement)
    return {'reflowed_items': list(ROWS), 'text_blocks': len(ROWS), 'allocated_bytes': 0}
