"""Verify real move selection and native gimmick priority on the next90 ROM."""

from hashlib import sha256

from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_terastal_items as items, native_terastal_selection as selection
from gba_tool.battle_party_tail import BATTLE_POINTER
from gba_tool.native_cud_chew import TERA_STORAGE_START
from research_ue56_warp import Session
from test_milk_drink_mgba import (
    A, ATTACKER, BATTLE_FLAGS, CALLBACK, CHOOSE_ACTION, CHOOSE_MOVE, CHOOSE_TARGET, COUNT, CURRENT_MOVE,
    ENEMY_PARTY, MAGIKARP, PARTY_MON_SIZE, PLAYER_CONTROLLER, PLAYER_INPUT, SPLASH, STATE, TARGET,
    battle_mons, byte, halfword, pulse, seed_ram,
)

SELECT = 3
MONS, PARTY, DISPLAYED = 0x02024084, 0x020244EC, 0x02022E2C
MEGA_KEY, Z_RING, DYNAMAX_BAND = 120, 622, 701
DYNAMAX_REGION_FLAG = 0x278
TERAPAGOS, STARSTORM = 1318, 993


def until(game, condition, failure, *, confirm=True, limit=2300):
    for frame in range(limit):
        if condition():
            return
        game.run(1, (A,) if confirm and frame % 80 < 4 else ())
    raise AssertionError((failure, hex(game.word(CALLBACK)), byte(game, PLAYER_INPUT)))


def battle(game, fixture, species, held, encoded, key, *, opponent=143, opponent_level=50):
    game.restore(fixture)
    game.run(4)
    game.inject_script(b'\x79' + struct.pack('<HBHIIB', species, 10, held, 0, 0, 0) + b'\x02')
    game.run(30)
    game.inject_script(b'\x7B\0\0\1\0\x02')
    game.run(26)
    if key:
        game.inject_script(b'\x44' + struct.pack('<HH', key, 1) + b'\x02')
        game.run(30)
    if key == DYNAMAX_BAND:
        game.inject_script(b'\x29' + struct.pack('<H', DYNAMAX_REGION_FLAG) + b'\x02')
        game.run(22)
    if encoded:
        seed_ram(game, PARTY + items.BOX_FIELD, bytes((items.TAG + encoded,)))
    else:
        assert byte(game, PARTY + items.BOX_FIELD) == 0
    game.inject_script(b'\xB6' + struct.pack('<HBH', opponent, opponent_level, 0) + b'\xB7\x02')
    until(game, lambda: game.word(CALLBACK) == CHOOSE_ACTION and byte(game, PLAYER_INPUT) == 0x12,
          'native battle action menu')
    game.run(25)
    seed_ram(game, MONS + 88 + 12, struct.pack('<4H', *([150] * 4)))
    seed_ram(game, MONS + 88 + 0x24, bytes([40] * 4))
    pulse(game, A)
    assert game.word(PLAYER_CONTROLLER) == CHOOSE_MOVE
    game.run(30)


def modes(game):
    ptr = game.word(selection.GIMMICKS)
    return int.from_bytes(game.read(ptr, 2), 'little') & 7


def spent(game):
    ptr = game.word(selection.GIMMICKS)
    return (bool(halfword(game, ptr) & 0x0140), bool(byte(game, ptr + 0xC) & 5),
            bool(byte(game, ptr + 0xE) & 5))


def tera_state(game):
    base = game.word(BATTLE_POINTER)
    return game.read(base + TERA_STORAGE_START, 2)


def starstorm(game, fixture):
    game.restore(fixture)
    game.run(3)
    for species in (TERAPAGOS, 25):
        game.inject_script(b'\x79' + struct.pack('<HBHIIB', species, 10, 0, 0, 0, 0) + b'\x02')
        game.run(28)
    for slot, move in ((0, STARSTORM), (1, SPLASH)):
        game.inject_script(b'\x7B' + struct.pack('<BBH', slot, 0, move) + b'\x02')
        game.run(25)
    seed_ram(game, PARTY + items.BOX_FIELD, bytes((items.TAG + selection.STELLAR,)))
    game.inject_script(b'\xB6' + struct.pack('<HBH', MAGIKARP, 6, 0) + b'\xB7\x02')
    seeded = False
    for frame in range(4500):
        game.run(1, (A,) if frame % 110 < 12 else ())
        if not seeded and not byte(game, COUNT) and halfword(game, ENEMY_PARTY + 32) == MAGIKARP:
            seed_ram(game, BATTLE_FLAGS, struct.pack('<I', game.word(BATTLE_FLAGS) | 1))
            seed_ram(game, ENEMY_PARTY + PARTY_MON_SIZE, game.read(ENEMY_PARTY, PARTY_MON_SIZE))
            seeded = True
        if game.word(CALLBACK) == CHOOSE_ACTION and byte(game, PLAYER_INPUT) == 0x12:
            break
    else:
        raise AssertionError('Native double battle action menu did not open')
    assert seeded and byte(game, COUNT) == 4
    game.run(25)
    mons = battle_mons(game)
    seed_ram(game, MONS + 6, struct.pack('<H', 999))
    for address in mons[1:]:
        seed_ram(game, address + 12, struct.pack('<4H', *([SPLASH] * 4)))
        seed_ram(game, address + 0x24, bytes([40] * 4))
    before = [halfword(game, address + 0x28) for address in mons]
    pulse(game, A)
    assert game.word(PLAYER_CONTROLLER) == CHOOSE_MOVE
    pulse(game, SELECT)
    assert modes(game) == selection.SELECT_TERA
    pulse(game, A)
    picker = game.word(PLAYER_CONTROLLER) == CHOOSE_TARGET
    if picker:
        pulse(game, A)
    hits = set()
    for frame in range(2200):
        after = [halfword(game, address + 0x28) for address in mons]
        if halfword(game, CURRENT_MOVE) == STARSTORM and byte(game, ATTACKER) == 0:
            target = byte(game, TARGET)
            if target in (1, 3) and after[target] < before[target]:
                hits.add(target)
            if hits == {1, 3}:
                break
        game.run(1, (A,) if frame % 45 < 3 else ())
    assert hits == {1, 3} and after[2] == before[2], (hits, before, after)
    assert tera_state(game) == bytes((1, selection.STELLAR))
    return {'first_turn_target_picker': picker, 'hit_battlers': sorted(hits),
            'hp_before': before, 'hp_after': after}


def verify(image, digest):
    assert sha256(image.read_bytes()).hexdigest() == digest
    cases = (
        ('unassigned', 25, 0, 0, 0, 0),
        ('fire', 25, 0, 11, 0, selection.SELECT_TERA),
        ('stellar', 25, 0, 25, 0, selection.SELECT_TERA),
        ('mega before tera', 160, 697, 11, MEGA_KEY, 4),
        ('z before tera', 25, 623, 11, Z_RING, 1),
        ('dynamax fallback', 25, 0, 0, DYNAMAX_BAND, 3),
        ('tera before dynamax', 25, 0, 11, DYNAMAX_BAND, selection.SELECT_TERA),
    )
    results = []
    with TemporaryDirectory(prefix='next90-tera-selection-') as directory:
        game = Session(image, Path(directory))
        try:
            fixture = STATE.read_bytes()
            for label, species, held, encoded, key, expected in cases:
                battle(game, fixture, species, held, encoded, key)
                old_types = game.read(MONS + 33, 2)
                pulse(game, SELECT)
                selected = modes(game)
                assert selected == expected, (label, selected, expected)
                assert tera_state(game) == b'\0\0', label
                case = {'case': label, 'selected_mode': selected}
                if selected == selection.SELECT_TERA:
                    pulse(game, A)
                    until(game, lambda: tera_state(game) == bytes((1, encoded)), label + ' commit')
                    assert modes(game) == 0 and not any(spent(game)), label
                    types = game.read(MONS + 33, 2)
                    assert types == (old_types if encoded == 25 else bytes((encoded - 1,)) * 2), label
                    text = selection.TEXTS[encoded == 25]
                    until(game, lambda: game.read(DISPLAYED, len(text)) == text, label + ' message', confirm=False)
                    case.update(confirmed=True, battle_types=list(types))
                if selected in (1, 3, 4):
                    index = (4, 1, 3).index(selected)
                    pulse(game, A)
                    until(game, lambda: spent(game)[index], label + ' stock commit')
                    assert tera_state(game) == b'\0\0', label
                    case.update(confirmed=True, stock_spent=list(spent(game)))
                print(label, 'passed', flush=True)
                results.append(case)
            spread = starstorm(game, fixture)
            print('Stellar Starstorm spread passed', flush=True)
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'cases': results, 'starstorm': spread, 'user_save_used': False}
