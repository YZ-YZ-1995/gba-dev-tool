"""Remove Champions Freeze-Dry from UE55's native Sheer Force membership."""
import hashlib
import struct

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

MOVE = 573
INDEX = 110
REPLACEMENT = 552
ROW = bytes.fromhex('00460f64140a000012000109')


def install(project):
    rom = project.rom
    source = SOURCE.read_bytes()
    start = source.find(b'[MOVE_FREEZE_DRY]')
    end = source.find(b'[MOVE_', start + 1)
    if (rom.sha256 != VERIFIED_SHA256 or hashlib.sha256(source).hexdigest() != SOURCE_SHA256
            or start < 0 or end < start
            or b'#if B_UPDATED_MOVE_DATA < GEN_CHAMPIONS' not in source[start:end]
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '冷冻干燥'):
        raise RomError('Freeze-Dry requires the verified ROM and pinned Champions source')
    at = project.move_addition.offset('stats') + MOVE * 12
    layout = project.native_move_traits.layout['sheer_force']
    members = layout['members']
    if (rom.read(at, 12) != ROW or members[INDEX - 1:INDEX + 1] != [REPLACEMENT, MOVE]
            or members.count(MOVE) != 1
            or not rom._writable(layout['offset'] + INDEX * 2, layout['offset'] + INDEX * 2 + 2)):
        raise RomError('Freeze-Dry row or writable native Sheer Force list differs')
    with rom.transaction('Remove Champions Freeze-Dry Sheer Force bonus'):
        rom.write(layout['offset'] + INDEX * 2, struct.pack('<H', REPLACEMENT))
        if MOVE in project.native_move_traits.layout['sheer_force']['members']:
            raise RomError('Freeze-Dry remains in the native Sheer Force list')
    return MOVE
