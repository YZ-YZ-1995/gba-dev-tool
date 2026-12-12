"""Verify native Dynamax counters and reversion through the real wild battle menus."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import battle_party_tail as tail
from research_ue56_warp import Session
from test_milk_drink_mgba import (
    A, BATTLE_MON_SIZE, CALLBACK, CHOOSE_ACTION, COUNT, MAGIKARP, MONS, PLAYER_INPUT,
    SPLASH, STATE, byte, halfword, pulse,
)
from test_next90_terastal_selection_mgba import (
    DYNAMAX_BAND, DYNAMAX_REGION_FLAG, SELECT, modes, until,
)

PIKACHU = 25
BATTLE_RECORD, DYNAMAX_TIMER = 0x30, 0x2B


def action_menu(game):
    return game.word(CALLBACK) == CHOOSE_ACTION and byte(game, PLAYER_INPUT) == 0x12


def begin(game):
    game.restore(STATE.read_bytes())
    game.run(4)
    for script, frames in (
        (b'\x79' + struct.pack('<HBHIIB', PIKACHU, 10, 0, 0, 0, 0), 30),
        (b'\x7B' + struct.pack('<BBH', 0, 0, SPLASH), 26),
        (b'\x44' + struct.pack('<HH', DYNAMAX_BAND, 1), 30),
        (b'\x29' + struct.pack('<H', DYNAMAX_REGION_FLAG), 22),
        (b'\xB6' + struct.pack('<HBH', MAGIKARP, 10, 0) + b'\xB7', 1),
    ):
        game.inject_script(script + b'\x02')
        game.run(frames)
    until(game, lambda: action_menu(game), 'Dynamax wild battle action menu')
    game.run(25)
    assert byte(game, COUNT) == 2


def battlers(game):
    base = game.word(tail.BATTLE_POINTER)
    return [
        {'max_hp': halfword(game, MONS + index*BATTLE_MON_SIZE + 0x2C),
         'hp': halfword(game, MONS + index*BATTLE_MON_SIZE + 0x28),
         'dynamax_timer': (byte(game, base + index*BATTLE_RECORD + DYNAMAX_TIMER) & 6) >> 1}
        for index in range(2)
    ]


def run(game, *, screenshots=None):
    begin(game)
    initial = battlers(game)
    assert [(v['hp'], v['max_hp'], v['dynamax_timer']) for v in initial] == [(30, 30, 0), (25, 25, 0)]
    turns = []
    for turn in range(1, 5):
        pulse(game, A)
        game.run(30)
        if turn == 1:
            pulse(game, SELECT)
            assert modes(game) == 3
        pulse(game, A)
        until(game, lambda: action_menu(game), f'Dynamax round {turn}', limit=6000)
        game.run(20)
        state = battlers(game)
        duration = max(3-turn, 0)
        assert all(v['dynamax_timer'] == duration for v in state), (turn, state)
        sizes = (60, 50) if duration else (30, 25)
        assert [(v['hp'], v['max_hp']) for v in state] == [(value, value) for value in sizes], (turn, state)
        turns.append({'turn': turn, 'battlers': state})
        if screenshots is not None and turn in (1, 3):
            game.screenshot(screenshots / f'dynamax-turn-{turn}.png')
    pulse(game, A)
    game.run(30)
    pulse(game, SELECT)
    assert modes(game) != 3, 'Dynamax must remain spent after reverting'
    return {'initial': initial, 'turns': turns, 'dynamax_not_reusable': True}


def verify(image: Path, digest: str, *, screenshots: Path | None = None):
    assert sha256(image.read_bytes()).hexdigest() == digest
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='next100-dynamax-duration-') as directory:
        game = Session(image, Path(directory))
        try:
            report = run(game, screenshots=screenshots)
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro',
            'user_save_used': False, **report}
