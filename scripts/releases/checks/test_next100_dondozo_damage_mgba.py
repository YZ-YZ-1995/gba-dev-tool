"""Verify restored native Max Move power and damage against a Lv. 1 opponent."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from research_next100_dondozo_damage_mgba import (
    HOST, MAGIKARP, MOVE, SURF, TACKLE, WATERFALL, Session, start_battle, trace_turn,
)

GYARADOS, RATTATA = 130, 19
CASES = (
    (HOST, MAGIKARP, TACKLE, 40, 786, 90),
    (HOST, MAGIKARP, SURF, 90, 797, 130),
    (HOST, MAGIKARP, WATERFALL, 80, 796, 130),
    (HOST, MAGIKARP, MOVE, 80, 802, 130),
    (HOST, RATTATA, WATERFALL, 80, 796, 130),
    (HOST, RATTATA, MOVE, 80, 802, 130),
    (GYARADOS, MAGIKARP, WATERFALL, 80, 796, 130),
)


def verify(image: Path, digest: str):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    cases = []
    with TemporaryDirectory(prefix='next100-dondozo-damage-') as temporary:
        directory = Path(temporary)
        isolated = directory / 'isolated.gba'
        isolated.write_bytes(payload)
        game = Session(isolated, directory)
        try:
            for species, enemy, base, base_power, max_move, max_power in CASES:
                checkpoint = start_battle(game, base, species=species, enemy=enemy)
                row = {'species': species, 'level': 100, 'enemy_species': enemy, 'base_move': base}
                for dynamax, expected_move, expected_power in (
                        (False, base, base_power), (True, max_move, max_power)):
                    trial = trace_turn(game, checkpoint, dynamax=dynamax)
                    hit = trial['hit']
                    assert hit is not None, (species, base, dynamax, trial['last'])
                    assert (hit['move'], hit['power'], hit['foe_level']) == (expected_move, expected_power, 1), hit
                    assert hit['foe_hp'] == hit['foe_party_hp'] == 0 and hit['damage'] >= hit['hp_lost'] > 1, hit
                    initial_max = trial['initial']['player_max_hp']
                    assert hit['player_max_hp'] == initial_max * (2 if dynamax else 1), hit
                    assert hit['after_menu_reentry'] == (enemy == MAGIKARP), hit
                    row['dynamax' if dynamax else 'normal'] = hit
                cases.append(row)
            checkpoint = start_battle(game, WATERFALL, commander_partner=True)
            combined = trace_turn(game, checkpoint, dynamax=True)
            commander_hit = combined['hit']
            assert commander_hit and (commander_hit['move'], commander_hit['power'], commander_hit['foe_level']) == (796, 130, 1)
            assert commander_hit['after_menu_reentry'] and commander_hit['foe_hp'] == commander_hit['foe_party_hp'] == 0
            assert commander_hit['damage'] >= commander_hit['hp_lost'] > 1
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro', 'battles': cases,
            'commander_dynamax_double_battle': commander_hit,
            'user_save_loaded': False, 'user_save_written': False}
