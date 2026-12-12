"""Apply the pinned Champions slicing flags through UE55's existing Sharpness list."""

import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = ((232, '金属爪'), (306, '撕裂爪'), (337, '龙爪'), (421, '暗影爪'),
        (906, '克命爪'), (947, '鼠数儿'), (962, '精神剑'))


def install(project):
    if (project.rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Sharpness flags require the verified ROM and pinned move data')
    for ident, name in ROWS:
        if project.adapter.get_record('moves', ident)['name'].strip() != name:
            raise RomError('Sharpness move identity differs: ' + name)
    return project.native_move_traits.extend({'slicing': [ident for ident, _ in ROWS]})
