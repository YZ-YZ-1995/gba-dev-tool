"""Register Rage Fist with the existing Iron Fist membership check."""
import hashlib
from pathlib import Path

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


MOVE = 976
REFERENCE_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'
REFERENCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'


def install(project):
    raw = REFERENCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != REFERENCE_SHA256:
        raise RomError('Rage Fist reference differs')
    text = raw.decode('utf8')
    start = text.index('[MOVE_RAGE_FIST]')
    definition = text[start:text.index('\n    [MOVE_', start + 1)]
    if '.punchingMove = TRUE' not in definition:
        raise RomError('Rage Fist is not marked as punching in reference')
    record = project.adapter.get_record('moves', MOVE)
    if (project.rom.sha256 != VERIFIED_SHA256 or record['name'] != '愤怒之拳'
            or record['power'] != 50 or record['type'] != 7 or record['category'] != 0
            or not record['flags'] & 1):
        raise RomError('Rage Fist numeric move differs')
    before = project.native_move_traits.layout['punching']['members']
    if MOVE in before:
        raise RomError('Rage Fist is already classified as punching')
    with project.rom.transaction('Classify Rage Fist as a punching move'):
        after = project.native_move_traits.extend({'punching': [MOVE]})['punching']['members']
        if after != before + [MOVE]:
            raise RomError('Rage Fist punching classification differs')
    # shortcut: hit-based power is not implemented; add a per-Pokémon battle counter.
    return {'move': MOVE, 'trait': 'punching', 'hit_based_power_implemented': False}
