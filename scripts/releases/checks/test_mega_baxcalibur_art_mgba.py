"""Confirm Mega Baxcalibur's native visible picture through a real battle menu."""

import struct

from gba_tool import native_mega_baxcalibur_art as art

from test_native_mega_feraligatr_mgba import PARTY, STATE, pulse, snapshot
from test_native_mega_greninja_mgba import choose_fight, wait_for_action
from test_next36_mega_mgba import await_frames, gift
from test_next37_ability_update_mgba import write
from test_ogerpon_mask_art_mgba import DISPLAY_NAMES, visible
from test_ogerpon_mask_summary_mgba import open_summary, visible as summary_picture
from test_rare_evolution_art_mgba import identify


def start(game, shiny, *, species=art.SPECIES, stone=art.STONE, tag=0):
    game.restore(STATE.read_bytes())
    game.frame = 0
    game.run(3)
    gift(game, species, 5, stone)
    identify(game, PARTY, species, tag, shiny)


def run_case(game, shiny, ordinary, mega, *, species=art.SPECIES, stone=art.STONE, tag=0):
    start(game, shiny, species=species, stone=stone, tag=tag)
    open_summary(game)
    portrait = summary_picture(game, ordinary, shiny)

    start(game, shiny, species=species, stone=stone, tag=tag)
    write(game, PARTY + 44, struct.pack('<4H4B', *([150] * 4), *([20] * 4)))
    game.inject_script(b'\x44' + struct.pack('<HH', 120, 1) + b'\x02')
    game.run(25)
    original = game.read(PARTY, 100)
    game.inject_script(b'\xB6' + struct.pack('<HBH', 129, 10, 0) + b'\xB7\x02')
    game.run(330)
    before_state = wait_for_action(game)
    before = visible(game, dict(zip(DISPLAY_NAMES, ordinary)), {'back'})['back']
    choose_fight(game)
    pulse(game, 3)
    assert snapshot(game)['mega'] and bytes.fromhex(snapshot(game)['mega'])[0] & 7 == 4
    pulse(game, 8, 1)

    def committed():
        state = snapshot(game)
        return state['mega'] and bytes.fromhex(state['mega'])[1] & 4 and state['stats'] != before_state['stats']

    await_frames(game, committed, 4000, 'Native Mega commit', advance=True)
    assert game.read(PARTY, 100) == original
    state = wait_for_action(game)
    assert state['stats'][0] == state['party_species'] == species
    after = visible(game, dict(zip(DISPLAY_NAMES, mega)), {'back'})['back']
    assert before['palette'] == after['palette'] == ('shiny' if shiny else 'normal')
    return {'shiny': shiny, 'ordinary_summary': portrait, 'before': before, 'mega': after,
            'ordinary_stats': before_state['stats'], 'battle_stats': state['stats'],
            'ordinary_ability': before_state['ability'], 'battle_ability': state['ability'],
            'battle_types': state['types']}
