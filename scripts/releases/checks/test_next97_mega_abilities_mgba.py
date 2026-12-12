"""Check the next97 Mega abilities in isolated native battles and party switches."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from test_mega_tatsugiri_mgba import start_battle as start_tatsugiri
from gba_tool import native_tatsugiri_pose as poses
from test_native_mega_feraligatr_mgba import MONS, choosing, halfword, pulse, snapshot
from test_next36_mega_mgba import (
    BACKUP, CONFIRM, TOGGLE_MEGA, assert_party_unchanged, await_frames, open_move_menu,
)
from test_next37_ability_update_mgba import OPPONENT, Session, battle as start_heatran, write
from test_zero_to_hero_mgba import run_switch

POSE_TAGS = (0, poses.TAG + 1, poses.TAG + 2)
WATER_COMPACTION, PREMIUM_GRADE = 195, 332
HEATRAN, HEATRANITE = 538, 769
TACKLE, WATER_GUN, SPLASH = 33, 55, 150
DEFENSE, SP_ATTACK = MONS + 26, MONS + 28
RECORDED_ABILITY = 0x0203F00A
NEUTRAL_STAGE, MAX_STAGE = 6, 12


def stage(game, address):
    return game.read(address, 1)[0]


def play_turn(game, *, mega=False, foe_move=None, on_foe_move=None):
    open_move_menu(game)
    if mega:
        pulse(game, TOGGLE_MEGA)
        selected = snapshot(game)
        assert bytes.fromhex(selected['mega'])[0] & 7 == 4, selected
    pulse(game, CONFIRM, 1)
    seen_foe_move = False

    def next_action():
        nonlocal seen_foe_move
        if (not seen_foe_move and foe_move is not None and game.read(0x0202420B, 1) == b'\x01'
                and halfword(game, 0x020241EA) == foe_move):
            seen_foe_move = True
            if on_foe_move is not None:
                on_foe_move()
        return choosing(game)

    await_frames(game, next_action, 6500, 'next action after Mega ability', advance=True)
    assert foe_move is None or seen_foe_move, (foe_move, snapshot(game))
    game.run(30)
    return snapshot(game)


def enemy_move(game, move):
    write(game, OPPONENT + 12, struct.pack('<4H', *([move] * 4)))
    write(game, OPPONENT + 36, b'\x20' * 4)


def heatran(game):
    opened = start_heatran(game, HEATRAN, HEATRANITE, 35, 0, SPLASH, 15, WATER_GUN)
    assert stage(game, DEFENSE) == NEUTRAL_STAGE and opened['ability'] == 18, opened
    opening = game.state()
    cases = []

    def hit(move, *, evolve, initial, expected):
        game.restore(opening)
        ability = WATER_COMPACTION if evolve else 18

        def set_defense_stage():
            assert snapshot(game)['ability'] == ability, snapshot(game)
            write(game, DEFENSE, bytes((initial,)))

        enemy_move(game, move)
        after = play_turn(game, mega=evolve, foe_move=move,
                          on_foe_move=set_defense_stage if initial != NEUTRAL_STAGE else None)
        damage = opened['hp'][0] - after['hp'][0]
        reached = stage(game, DEFENSE)
        assert after['stats'][0] == HEATRAN and after['ability'] == ability, after
        assert damage > 0 and reached == expected, (move, evolve, initial, reached, damage, after)
        cases.append({'move': move, 'ability': ability, 'mega': evolve, 'damage': damage,
                      'defense_stage_before': initial - NEUTRAL_STAGE,
                      'defense_stage_after': reached - NEUTRAL_STAGE})

    hit(WATER_GUN, evolve=False, initial=NEUTRAL_STAGE, expected=NEUTRAL_STAGE)
    hit(TACKLE, evolve=True, initial=NEUTRAL_STAGE, expected=NEUTRAL_STAGE)
    hit(WATER_GUN, evolve=True, initial=NEUTRAL_STAGE, expected=NEUTRAL_STAGE + 2)
    hit(WATER_GUN, evolve=True, initial=MAX_STAGE - 1, expected=MAX_STAGE)
    hit(WATER_GUN, evolve=True, initial=MAX_STAGE, expected=MAX_STAGE)
    return {'ability': WATER_COMPACTION, 'cases': cases}


def tatsugiri(game):
    cases = []
    for pose, tag in zip(poses.POSES, POSE_TAGS):
        original = start_tatsugiri(game, tag)
        before = snapshot(game)
        assert before['ability'] in (354, 114) and stage(game, SP_ATTACK) == NEUTRAL_STAGE, before
        assert halfword(game, RECORDED_ABILITY) == 0
        after = play_turn(game, mega=True)
        assert after['ability'] == PREMIUM_GRADE and stage(game, SP_ATTACK) == NEUTRAL_STAGE + 1, after
        assert halfword(game, RECORDED_ABILITY) == PREMIUM_GRADE
        steady = play_turn(game)
        assert steady['ability'] == PREMIUM_GRADE and stage(game, SP_ATTACK) == NEUTRAL_STAGE + 1, steady
        returns = []
        for _ in range(2):
            assert run_switch(game, 1)['stats'][0] == BACKUP
            returned = run_switch(game, 0)
            reached = stage(game, SP_ATTACK)
            assert snapshot(game)['ability'] == PREMIUM_GRADE and reached == NEUTRAL_STAGE + 1, returned
            assert halfword(game, RECORDED_ABILITY) == PREMIUM_GRADE
            returns.append(reached - NEUTRAL_STAGE)
        assert_party_unchanged(game, original)
        cases.append({'pose': pose, 'tag': tag, 'on_mega': 1, 'on_return': returns})
    return {'ability': PREMIUM_GRADE, 'recorded_ability': PREMIUM_GRADE, 'poses': cases}


def verify(image: Path, digest: str):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    with TemporaryDirectory(prefix='ue56-next97-mega-') as temporary:
        folder = Path(temporary)
        fixture = folder / 'isolated.gba'
        fixture.write_bytes(payload)
        game = Session(fixture, folder)
        try:
            return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro',
                    'heatran': heatran(game), 'tatsugiri': tatsugiri(game),
                    'user_save_loaded': False, 'user_save_written': False}
        finally:
            game.close()
