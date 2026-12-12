"""Verify the released text and execute the corrected native battle paths."""

from gba_tool import official_ability_fixes, official_text_fixes
from gba_tool.adapters import encode_text
from gba_tool.rom import RomImage
from test_official_cud_chew import verify as verify_cud_chew, verify_summaries
from test_official_moves import verify as verify_moves


def verify(image):
    rom = RomImage(image)
    checked = {'items': 0, 'moves': 0, 'abilities': 0}
    for kind, ids, cells, _, expected in official_text_fixes._descriptions(rom):
        for ident, cell in zip(ids, cells, strict=True):
            assert rom.read(rom.pointer(cell), len(expected)) == expected, (kind, ident)
            checked[kind] += 1

    descriptions = rom.pointer(0x1C4)
    for ident, text in official_ability_fixes.DESCRIPTIONS.items():
        expected = encode_text(text)
        assert rom.read(rom.pointer(descriptions + ident * 4), len(expected)) == expected, ident
        checked['abilities'] += 1

    return {'cud_chew': verify_cud_chew(image), 'moves': verify_moves(image),
            'descriptions': checked, 'ability_summary_layout': verify_summaries(image)}
