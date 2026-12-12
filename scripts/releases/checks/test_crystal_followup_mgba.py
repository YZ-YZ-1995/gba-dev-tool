"""Verify how teammates can combine crystallization and native battle mechanics."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_terastal_items as items, native_terastal_selection as selection
from gba_tool.battle_party_tail import BATTLE_POINTER
from gba_tool.native_mega_feraligatr import INDEXES
from research_ue56_warp import Session
from test_milk_drink_mgba import (
    A, BATTLE_FLAGS, CHOOSE_MOVE, CHOOSE_TARGET, COUNT, CURRENT_MOVE, ENEMY_PARTY, MAGIKARP, MONS,
    PARTY_MON_SIZE, PLAYER_CONTROLLER, SPLASH, battle_mons, byte, halfword, seed_ram,
)
from test_next36_mega_mgba import STATE, gift, open_move_menu
from test_next90_terastal_selection_mgba import (
    DYNAMAX_BAND, DYNAMAX_REGION_FLAG, MEGA_KEY, PARTY, SELECT, Z_RING, modes, spent,
    tera_state, until,
)
from test_next100_dynamax_duration_mgba import BATTLE_RECORD, DYNAMAX_TIMER, action_menu, battlers
from test_zero_to_hero_mgba import DOWN, INPUT, MENU_CURSOR, MENU_HEAP, RIGHT, pulse, wait_for


CRYSTAL = (1, 0, SPLASH)
MEGA = (160, 697, SPLASH)
Z = (25, 623, 33)
MAX = (27, 0, SPLASH)
FIRE, NORMAL_Z_MOVE, FERALIGATR_MEGA = 11, 676, 1327
CRYSTAL_TYPES = (FIRE, selection.STELLAR)
STOCK_MECHANICS = (
    ('mega', MEGA, 4, 0, lambda game: halfword(game, MONS) == FERALIGATR_MEGA),
    ('z', Z, 1, 1, lambda game: halfword(game, CURRENT_MOVE) == NORMAL_Z_MOVE),
    ('dynamax', MAX, 3, 2, lambda game: battlers(game)[0]['dynamax_timer'] > 0),
)


def _hold_opponents(game):
    # Dynamax reversion can restore the wild opponent's original low max HP.
    for enemy in battle_mons(game)[1::2]:
        for offset in (0x28, 0x2C):
            seed_ram(game, enemy + offset, struct.pack('<H', 999))
        seed_ram(game, enemy + 12, struct.pack('<4H', *([SPLASH] * 4)))
        seed_ram(game, enemy + 0x24, bytes([40] * 4))


def _begin(game, party, *, crystal_slot, encoded, double=False):
    game.restore(STATE.read_bytes())
    game.run(4)
    for slot, (species, item, move) in enumerate(party):
        gift(game, species, 15, item)
        game.inject_script(b'\x7B' + struct.pack('<BBH', slot, 0, move) + b'\x02')
        game.run(26)
    for key in (MEGA_KEY, Z_RING, DYNAMAX_BAND):
        game.inject_script(b'\x44' + struct.pack('<HH', key, 1) + b'\x02')
        game.run(30)
    game.inject_script(b'\x29' + struct.pack('<H', DYNAMAX_REGION_FLAG) + b'\x02')
    game.run(22)
    seed_ram(game, PARTY + crystal_slot * PARTY_MON_SIZE + items.BOX_FIELD, bytes((items.TAG + encoded,)))
    game.inject_script(b'\xB6' + struct.pack('<HBH', MAGIKARP, 5, 0) + b'\xB7\x02')
    seeded = False
    for frame in range(3500):
        game.run(1, (A,) if frame % 80 < 4 else ())
        if double and not seeded and not byte(game, COUNT) and halfword(game, ENEMY_PARTY + 32) == MAGIKARP:
            seed_ram(game, BATTLE_FLAGS, struct.pack('<I', game.word(BATTLE_FLAGS) | 1))
            seed_ram(game, ENEMY_PARTY + PARTY_MON_SIZE, game.read(ENEMY_PARTY, PARTY_MON_SIZE))
            seeded = True
        if action_menu(game):
            break
    else:
        raise AssertionError('Initial battle menu did not open')
    assert byte(game, COUNT) == (4 if double else 2)
    game.run(25)
    _hold_opponents(game)


def _switch(game, slot):
    pulse(game, DOWN, wait=12)
    pulse(game, A, wait=55)
    wait_for(game, lambda: game.word(MENU_HEAP) and byte(game, INPUT) == 0x16, 240)
    game.run(45)
    if byte(game, MENU_CURSOR) == 0:
        pulse(game, RIGHT, wait=20)
    for _ in range(5):
        if byte(game, MENU_CURSOR) == slot:
            break
        pulse(game, DOWN, wait=20)
    assert byte(game, MENU_CURSOR) == slot
    pulse(game, A, wait=55)
    pulse(game, A, wait=110)
    until(game, lambda: halfword(game, INDEXES) == slot and action_menu(game), 'switch to teammate')
    game.run(20)
    _hold_opponents(game)


def _pick(game):
    open_move_menu(game)
    pulse(game, SELECT, wait=35)
    return modes(game)


def _cancel_move(game):
    pulse(game, 0, wait=20)
    until(game, lambda: action_menu(game), 'return to action menu', confirm=False)


def _advance(game):
    until(game, lambda: action_menu(game), 'end of move turn', limit=6000)
    game.run(20)


def _activate(game, label, mode, committed):
    actual = _pick(game)
    assert actual == mode, (label, 'selection', mode, actual, spent(game), tera_state(game).hex())
    pulse(game, A, wait=16)
    until(game, committed, label + ' commit', limit=4500)
    _advance(game)


def _activate_stock(game, case):
    name, _, mode, flag, effect = case
    _activate(game, name, mode, lambda: spent(game)[flag] and effect(game))


def _four_mechanics(game, encoded, order):
    stocks = {case[0]: case for case in STOCK_MECHANICS}
    crystal_slot = order.index('crystal')
    party = [CRYSTAL if name == 'crystal' else stocks[name][1] for name in order]
    _begin(game, party, crystal_slot=crystal_slot, encoded=encoded)
    crystal = bytes((crystal_slot + 1, encoded))
    for slot, name in enumerate(order):
        if slot:
            _switch(game, slot)
        if name == 'crystal':
            _activate(game, name, selection.SELECT_TERA, lambda: tera_state(game) == crystal)
            if slot == 0:
                assert _pick(game) == 0, 'The crystalline Pokémon itself may not Dynamax'
                _cancel_move(game)
        else:
            _activate_stock(game, stocks[name])
    assert all(spent(game)) and tera_state(game) == crystal
    return {'type': encoded, 'activated': list(order)}


def _reverse(game, encoded, *, independent):
    results = []
    for case in STOCK_MECHANICS:
        name, stock, mode, flag, _ = case
        _begin(game, (stock, CRYSTAL), crystal_slot=1, encoded=encoded)
        _activate_stock(game, case)
        if independent and encoded == FIRE:
            if mode == 3:
                for _ in range(2):
                    open_move_menu(game)
                    pulse(game, A, wait=16)
                    _advance(game)
                assert battlers(game)[0]['dynamax_timer'] == 0
            # Giving the stock user a crystal assignment now lets the test challenge its own exclusion.
            seed_ram(game, PARTY + items.BOX_FIELD, bytes((items.TAG + encoded,)))
            assert _pick(game) != selection.SELECT_TERA, (name, 'same party member')
            _cancel_move(game)
        _switch(game, 1)
        if independent:
            _activate(game, 'crystal after ' + name, selection.SELECT_TERA,
                      lambda: tera_state(game) == bytes((2, encoded)))
            assert spent(game)[flag]
            results.append({'type': encoded, 'activated': [name, 'crystal']})
        else:
            assert _pick(game) != selection.SELECT_TERA and tera_state(game) == bytes(2), mode
    return results


def _double(game, teammate, mode, flag, *, crystal_slot=0, crystal_activates=False, encoded=FIRE):
    party = (teammate, CRYSTAL) if crystal_slot else (CRYSTAL, teammate)
    first, second = (mode, selection.SELECT_TERA) if crystal_slot else (selection.SELECT_TERA, mode)
    _begin(game, party, crystal_slot=crystal_slot, encoded=encoded, double=True)
    assert _pick(game) == first
    pulse(game, A, wait=20)
    if game.word(PLAYER_CONTROLLER) == CHOOSE_TARGET:
        pulse(game, A, wait=20)
    second_controller = PLAYER_CONTROLLER + 8
    pulse(game, A, wait=28)
    assert game.word(second_controller) == CHOOSE_MOVE
    pulse(game, SELECT, wait=28)
    pending = byte(game, game.word(selection.GIMMICKS))
    assert pending >> 3 & 7 == second, (second, pending)
    pulse(game, A, wait=28)
    if game.word(second_controller) == CHOOSE_TARGET:
        pulse(game, A, wait=28)
    expected = bytes((crystal_slot + 1, encoded)) if crystal_activates else bytes(2)
    if crystal_activates and mode == 3:
        until(game, lambda: tera_state(game) == expected, 'double battle crystal commit', limit=4500)
        assert not spent(game)[flag], 'The teammate must Dynamax after the crystal activation'
    if crystal_activates and mode == 1:
        until(game, lambda: spent(game)[flag] and halfword(game, CURRENT_MOVE) == NORMAL_Z_MOVE,
              'double battle Z move', limit=4500)
    _advance(game)
    assert spent(game)[flag], (mode, spent(game))
    assert tera_state(game) == expected, (mode, tera_state(game))
    stock_battler = 0 if crystal_slot else 2
    if crystal_activates and mode == 4:
        assert halfword(game, battle_mons(game)[stock_battler]) == FERALIGATR_MEGA
    if mode == 3:
        clock = game.word(BATTLE_POINTER) + stock_battler * BATTLE_RECORD + DYNAMAX_TIMER
        assert byte(game, clock) & 6


def _verify(image: Path, digest: str, *, independent):
    assert sha256(image.read_bytes()).hexdigest() == digest
    with TemporaryDirectory(prefix='crystal-followup-mgba-') as directory:
        game = Session(image, Path(directory))
        try:
            cases = [_four_mechanics(game, encoded, ('crystal', 'mega', 'z', 'dynamax')) for encoded in CRYSTAL_TYPES]
            for encoded in (CRYSTAL_TYPES if independent else (FIRE,)):
                cases.extend(_reverse(game, encoded, independent=independent))
                if independent:
                    cases.append(_four_mechanics(game, encoded, ('mega', 'z', 'dynamax', 'crystal')))
            if independent:
                cases.append(_four_mechanics(game, FIRE, ('z', 'crystal', 'dynamax', 'mega')))
                cases.append(_four_mechanics(game, selection.STELLAR, ('dynamax', 'mega', 'crystal', 'z')))
            _double(game, MEGA, 4, 0, crystal_slot=1, crystal_activates=independent)
            _double(game, Z, 1, 1, crystal_activates=independent, encoded=selection.STELLAR if independent else FIRE)
            _double(game, MAX, 3, 2, crystal_activates=True)
            _double(game, MAX, 3, 2, crystal_slot=1, crystal_activates=True,
                    encoded=selection.STELLAR if independent else FIRE)
        finally:
            game.close()
    report = {'status': 'pass', 'rom_sha256': digest, 'cases': cases}
    if independent:
        report['same_turn_doubles'] = {'crystal_with_mega': True, 'crystal_with_z': True,
                                      'crystal_then_dynamax': True}
        report['same_member_still_blocked'] = True
    else:
        report['reverse_still_blocked'] = True
        report['same_turn_doubles'] = {'mega_first': True, 'z_first': True, 'crystal_then_dynamax': True}
    report['user_save_used'] = False
    return report


def verify(image: Path, digest: str):
    return _verify(image, digest, independent=False)


def verify_independent(image: Path, digest: str):
    return _verify(image, digest, independent=True)
