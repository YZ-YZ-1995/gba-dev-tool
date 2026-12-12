"""Exercise Milk Drink through the real single and double battle menus."""

import ctypes

from pathlib import Path
import struct

from research_ue56_warp import Session

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / 'artifacts/emulator/geometry-night-warp-1/after.state'

MILK, SPLASH, PROTECT, MAGIKARP = 208, 150, 182, 129
A, RIGHT = 8, 7
BATTLE_FLAGS, COUNT, MONS = 0x02022FEC, 0x0202406C, 0x02024084
ALLY_ABILITY, BATTLE_CONTEXT = 0x0203F004, 0x02024218

ENEMY_PARTY, PARTY_MON_SIZE, BATTLE_MON_SIZE = 0x02024744, 100, 88
CALLBACK, PLAYER_CONTROLLER, PLAYER_INPUT = 0x03005D04, 0x03005D60, 0x02023064
CHOOSE_ACTION, CHOOSE_MOVE, CHOOSE_TARGET = 0x0803BE75, 0x08057BFD, 0x08057825
ATTACKER, TARGET, CURRENT_MOVE, SCRIPT = 0x0202420B, 0x0202420C, 0x020241EA, 0x02024214


def byte(game, address):
    return game.read(address, 1)[0]


def halfword(game, address):
    return struct.unpack('<H', game.read(address, 2))[0]


def seed_ram(game, address, data):
    ctypes.memmove(game.locate(address, len(data)), data, len(data))


def battle_mons(game):
    return [MONS + index * BATTLE_MON_SIZE for index in range(byte(game, COUNT))]


def pulse(game, button):
    game.run(1, (button,))
    game.run(16)


def begin_battle(game, state, *, double, ally_move):
    game.restore(state)
    for species in (25, 4, 1):
        game.inject_script(b'\x79' + struct.pack('<HBHIIB', species, 5, 0, 0, 0, 0) + b'\x02')
        game.run(28)
    for party_slot, move in ((0, MILK), (1, ally_move)):
        game.inject_script(b'\x7b' + struct.pack('<BBH', party_slot, 0, move) + b'\x02')
        game.run(25)
    game.inject_script(b'\xb6' + struct.pack('<HBH', MAGIKARP, 5, 0) + b'\xb7\x02')
    seeded = False
    for frame in range(2900):
        game.run(1, (A,) if frame % 110 < 12 else ())
        if double and not seeded and not byte(game, COUNT) and halfword(game, ENEMY_PARTY + 32) == MAGIKARP:
            # The original intro sees two opponents and initializes all four controllers.
            seed_ram(game, BATTLE_FLAGS, struct.pack('<I', game.word(BATTLE_FLAGS) | 1))
            seed_ram(game, ENEMY_PARTY + PARTY_MON_SIZE, game.read(ENEMY_PARTY, PARTY_MON_SIZE))
            seeded = True
        if game.word(CALLBACK) == CHOOSE_ACTION and byte(game, PLAYER_INPUT) == 0x12:
            break
    else:
        raise AssertionError('The native battle action menu did not open')
    assert not double or seeded
    assert byte(game, COUNT) == (4 if double else 2)
    assert halfword(game, MONS + 12) == MILK
    if double:
        assert halfword(game, MONS + 2 * BATTLE_MON_SIZE + 12) == ally_move
    game.run(15)
