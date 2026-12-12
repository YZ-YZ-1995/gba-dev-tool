"""Pick up Tatsugirinite and Mega Evolve each saved pose in real mGBA battles."""

import struct

from gba_tool import native_mega_tatsugiri as feature
from gba_tool import native_tatsugiri_pose as poses

from test_native_mega_feraligatr_mgba import PARTY, choosing
from test_next36_mega_mgba import BACKUP, KEY_STONE, OPPONENT, await_frames, gift
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import STATE


def start_battle(game, tag):
    game.restore(STATE.read_bytes())
    game.run(3)
    gift(game, feature.SPECIES, 5, feature.STONE)
    gift(game, BACKUP, 15)
    record = bytearray(game.read(PARTY, 100))
    struct.pack_into('<H', record, poses.STORAGE, tag)
    struct.pack_into('<4H4B', record, 44, 1, 0, 0, 0, 35, 0, 0, 0)
    struct.pack_into('<H', record, 28, sum(struct.unpack_from('<24H', record, 32)) & 0xFFFF)
    write(game, PARTY, bytes(record))
    game.inject_script(b'\x44'+struct.pack('<HH', KEY_STONE, 1)+b'\x02')
    game.run(25)
    game.inject_script(b'\xb6'+struct.pack('<HBH', OPPONENT, 10, 0)+b'\xb7\x02')
    game.run(330)
    await_frames(game, lambda: choosing(game), 2400, 'initial Mega Tatsugiri action', advance=True)
    return bytes(record)
