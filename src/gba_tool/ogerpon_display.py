"""Use the requested Ogerpon species name in the native display tables."""

from .adapters import encode_text
from .rom import RomError


SPECIES = 1311
LEGACY_NAME = 'Ogerpon'
NAME = '厄诡碰'
NAME_AT = 0xF28951
MASK_TEXT_AT = 0x11BB328
MASK_TEXT_SIZE = 52
OLD_MASK_TEXT = 'Ogerpon携带后{换行}改变属性和特性，{换行}棘藤棒变同属性。'
MASK_TEXT = '厄诡碰携带后{换行}改变属性和特性，{换行}棘藤棒变同属性。'
MASK_TEXT_CELLS = (0xF41910, 0xF4193C, 0xF41968, 0x123967C)


def matches_mask_description(rom, start, size):
    return (start == MASK_TEXT_AT and size == MASK_TEXT_SIZE
            and rom.read(start, size) == encode_text(MASK_TEXT).ljust(size, b'\xff'))


def install(project):
    from .native_ogerpon_masks import _owner

    rom = project.rom
    _owner(rom)
    names = project.adapter.species_offset('species_names')
    cell = names + SPECIES * 11
    if (cell != NAME_AT or rom.read(cell, 11) != encode_text(LEGACY_NAME, 11)
            or (names, names + project.adapter.species_count * 11) not in rom.allocations
            or any(rom.pointer(at) != MASK_TEXT_AT for at in MASK_TEXT_CELLS)
            or rom.read(MASK_TEXT_AT, MASK_TEXT_SIZE) != encode_text(OLD_MASK_TEXT).ljust(MASK_TEXT_SIZE, b'\xff')):
        raise RomError('Reviewed Ogerpon name or mask description differs')
    with rom.transaction('Display 厄诡碰 in species names and mask descriptions'):
        rom.write(cell, encode_text(NAME, 11))
        rom.write(MASK_TEXT_AT, encode_text(MASK_TEXT).ljust(MASK_TEXT_SIZE, b'\xff'))
        _owner(rom)
    return {'species': SPECIES, 'name': NAME, 'mask_items': [845, 846, 847], 'allocated_bytes': 0}
