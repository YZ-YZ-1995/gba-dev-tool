"""Include Matcha Gotcha in the original self-thawing move list."""
import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .native_matcha_gotcha import BEFORE, EFFECT_POINTER, MOVE, validate
from .rom import RomError


def install(project):
    source = SOURCE.read_bytes()
    start = source.find(b'[MOVE_MATCHA_GOTCHA]')
    end = source.find(b'[MOVE_SYRUP_BOMB]', start)
    if (hashlib.sha256(source).hexdigest() != SOURCE_SHA256 or start < 0 or end < start
            or b'.thawsUser = TRUE' not in source[start:end] or validate(project)
            or project.rom.read(EFFECT_POINTER, 4) == BEFORE):
        raise RomError('Matcha Gotcha or its pinned self-thawing source differs')
    if MOVE in project.native_move_traits.layout['thaw']['members']:
        raise RomError('Matcha Gotcha is already in the native thawing list')
    project.native_move_traits.extend({'thaw': [MOVE]})
    return MOVE
