"""Reuse the native self-thawing move list for Hydro Steam."""
import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


MOVE = 963


def install(project):
    source = SOURCE.read_bytes()
    start = source.find(b'[MOVE_HYDRO_STEAM]')
    end = source.find(b'[MOVE_BLOOD_MOON]', start)
    if (project.rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(source).hexdigest() != SOURCE_SHA256
            or start < 0 or end < start or b'.thawsUser = TRUE' not in source[start:end]
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '水蒸气'):
        raise RomError('Hydro Steam or its pinned self-thawing source differs')
    if MOVE in project.native_move_traits.layout['thaw']['members']:
        raise RomError('Hydro Steam is already in the native thawing list')
    project.native_move_traits.extend({'thaw': [MOVE]})
    return MOVE
