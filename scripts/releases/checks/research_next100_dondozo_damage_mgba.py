"""Trace normal and Dynamax damage in isolated native wild battles."""

from argparse import ArgumentParser
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_commander as commander
from gba_tool.native_commander import HOST, MOVE
from gba_tool.native_terastal_damage import DAMAGE
from research_ue56_warp import Session
from test_milk_drink_mgba import (
    ATTACKER, BATTLE_FLAGS, COUNT, CURRENT_MOVE, ENEMY_PARTY, MONS, SCRIPT, TARGET, byte, halfword,
)
from test_native_mega_feraligatr_mgba import choosing, pulse
from test_next36_mega_mgba import STATE, await_frames, gift, open_move_menu
from test_next37_ability_update_mgba import write
from test_next90_terastal_selection_mgba import DYNAMAX_BAND, DYNAMAX_REGION_FLAG, SELECT, modes

MAGIKARP = 129
TACKLE, SURF, WATERFALL = 33, 57, 127
POWER = 0x020244E0
RNG = 0x03005D80
RESULT = 0x0202427C
FOE = MONS + 88


def start_battle(game, move, *, species=HOST, level=100, enemy=MAGIKARP, enemy_level=1, commander_partner=False):
    game.restore(STATE.read_bytes())
    game.frame = 0
    game.run(4)
    for flags in ((0x864, *range(0x867, 0x86A)), range(0x86A, 0x86F)):
        game.inject_script(b''.join(struct.pack('<BH', 0x29, flag) for flag in flags) + b'\x02')
        game.run(25)
    gift(game, species, level)
    if commander_partner:
        gift(game, commander.COMMANDER, 100)
        gift(game, 25, 12)
    game.inject_script(b'\x7B\0\0' + struct.pack('<H', move) + b'\x02')
    game.run(25)
    game.inject_script(b'\x44' + struct.pack('<HH', DYNAMAX_BAND, 1) + b'\x02')
    game.run(25)
    game.inject_script(b'\x29' + struct.pack('<H', DYNAMAX_REGION_FLAG) + b'\x02')
    game.run(25)
    game.inject_script(b'\xB6' + struct.pack('<HBH', enemy, enemy_level, 0) + b'\xB7\x02')
    if commander_partner:
        seeded = False
        for frame in range(3200):
            game.run(1, (8,) if frame % 110 < 12 else ())
            if not seeded and not byte(game, COUNT) and halfword(game, ENEMY_PARTY+32) == enemy:
                write(game, BATTLE_FLAGS, struct.pack('<I', game.word(BATTLE_FLAGS) | 1))
                write(game, ENEMY_PARTY+100, game.read(ENEMY_PARTY, 100))
                seeded = True
            if choosing(game):
                break
        assert seeded and choosing(game) and byte(game, COUNT) == 4
        assert byte(game, game.word(commander.BATTLE)+commander.STATE) == 0x14
        assert game.read(MONS+24, 8) == bytes((6, 8, 8, 8, 8, 8, 6, 6))
    else:
        game.run(330)
        await_frames(game, lambda: choosing(game), 2600, 'first Dondozo battle action', advance=True)
    game.run(38)
    assert (halfword(game, MONS), byte(game, MONS+42), halfword(game, MONS+12)) == (species, level, move)
    assert (halfword(game, FOE), byte(game, FOE+42)) == (enemy, enemy_level)
    return game.state()


def snapshot(game):
    return {'move': halfword(game, CURRENT_MOVE), 'attacker': byte(game, ATTACKER),
            'target': byte(game, TARGET), 'script': hex(game.word(SCRIPT)),
            'power': halfword(game, POWER), 'damage': struct.unpack('<i', game.read(DAMAGE, 4))[0],
            'result': byte(game, RESULT), 'player_hp': halfword(game, MONS+40),
            'player_max_hp': halfword(game, MONS+44), 'foe_hp': halfword(game, FOE+40),
            'foe_max_hp': halfword(game, FOE+44), 'foe_level': byte(game, FOE+42),
            'foe_party_hp': halfword(game, ENEMY_PARTY+86),
            'foe_party_max_hp': halfword(game, ENEMY_PARTY+88),
            'foe_party_level': byte(game, ENEMY_PARTY+84)}


def trace_turn(game, checkpoint, *, dynamax=False, extra_hp=None, fixed_rng=None):
    game.restore(checkpoint)
    if extra_hp is not None:
        for at in (FOE+40, FOE+44, ENEMY_PARTY+86, ENEMY_PARTY+88):
            write(game, at, struct.pack('<H', extra_hp))
    initial = snapshot(game)
    open_move_menu(game)
    if dynamax:
        pulse(game, SELECT)
    assert modes(game) == (3 if dynamax else 0)
    if fixed_rng is not None:
        write(game, RNG, struct.pack('<I', fixed_rng))
    pulse(game, 8, 1)
    previous = initial
    trace = []
    hit = None
    entered_action_menu = False
    for frame in range(5500):
        current = snapshot(game)
        entered_action_menu |= choosing(game)
        if ((current['attacker'], current['target']) == (0, 1)
                and current['foe_hp'] < previous['foe_hp'] and current['foe_max_hp'] == previous['foe_max_hp']):
            hit = {'frame': frame, 'after_menu_reentry': entered_action_menu,
                   'hp_lost': previous['foe_hp'] - current['foe_hp'], **current}
        if current != previous:
            changes = {key: value for key, value in current.items() if previous[key] != value}
            trace.append({'frame': frame, **changes})
            previous = current
        if hit is not None:
            break
        game.run(1, (8,) if frame % 50 < 4 else ())
    return {'dynamax': dynamax, 'extra_hp': extra_hp, 'initial': initial,
            'transitions': trace, 'last': previous, 'hit': hit}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--moves', type=int, nargs='+', default=(TACKLE, SURF, WATERFALL, MOVE))
    options = parser.parse_args()
    with TemporaryDirectory(prefix='next100-dondozo-probe-') as temporary:
        directory = Path(temporary)
        relocated = directory / 'isolated.gba'
        relocated.write_bytes(options.image.read_bytes())
        game = Session(relocated, directory)
        try:
            for move in options.moves:
                checkpoint = start_battle(game, move)
                for dynamax in (False, True):
                    print(json.dumps(trace_turn(game, checkpoint, dynamax=dynamax)), flush=True)
        finally:
            game.close()
