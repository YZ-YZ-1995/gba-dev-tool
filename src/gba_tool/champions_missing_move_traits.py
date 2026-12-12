"""Complete the pinned Champions punch and sound classifications."""
import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

# IDs are from the original UE55 move table, not upstream move numbers.
ROWS = {
    'punching': ((894, '暗冥强击', 'WICKED_BLOW'),
                 (895, '水流连打', 'SURGING_STRIKES'),
                 (908, '突飞猛扑', 'HEADLONG_RUSH')),
    'sound': ((215, '治愈铃声', 'HEAL_BELL'),
              (758, '魂舞烈音爆', 'CLANGOROUS_SOUL')),
}


def install(project):
    data = SOURCE.read_bytes()
    if project.rom.sha256 != VERIFIED_SHA256 or hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise RomError('Move traits require the verified ROM and pinned Champions source')
    for kind, entries in ROWS.items():
        for ident, name, symbol in entries:
            marker = ('[MOVE_' + symbol + ']').encode()
            if data.count(marker) != 1:
                raise RomError('Pinned move identity differs: ' + symbol)
            definition = data.split(marker, 1)[1].split(b'\n    [MOVE_', 1)[0]
            flag = b'.punchingMove = TRUE' if kind == 'punching' else b'.soundMove = TRUE'
            if flag not in definition or project.adapter.get_record('moves', ident)['name'].strip() != name:
                raise RomError('Move classification or native identity differs: ' + name)
    return project.native_move_traits.extend({kind: [ident for ident, _, _ in rows]
                                              for kind, rows in ROWS.items()})
