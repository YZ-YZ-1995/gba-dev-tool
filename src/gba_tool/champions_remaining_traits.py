"""Add four Gen 9 / Champions flags to the existing native move lists."""

import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = {'punching': ((979, '电光双击'),),
        'sound': ((1000, '龙声鼓舞'), (1001, '魅诱之声'), (1004, '精神噪音'))}


def install(project):
    if (project.rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Move flags require the verified ROM and pinned move data')
    for rows in ROWS.values():
        for ident, name in rows:
            if project.adapter.get_record('moves', ident)['name'].strip() != name:
                raise RomError('Move identity differs: ' + name)
    return project.native_move_traits.extend({kind: [ident for ident, _ in rows]
                                              for kind, rows in ROWS.items()})
