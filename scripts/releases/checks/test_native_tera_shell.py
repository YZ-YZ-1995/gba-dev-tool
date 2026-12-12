"""Run the installed Tera Shell through native effectiveness and damage."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import ability_shield, native_tera_shell as shell
from gba_tool.rom import GBA_BASE
from research_ue56_warp import Session
from test_milk_drink_mgba import (
    A, ATTACKER, CALLBACK, CHOOSE_ACTION, CHOOSE_MOVE, CURRENT_MOVE, PLAYER_CONTROLLER, PLAYER_INPUT,
    STATE, TARGET, battle_mons, byte, halfword, pulse, seed_ram,
)
from test_native_gen9_moves import NativeFlowerTrickTests
from test_native_revival_blessing import call, get, put

RAM_BATTLE = 0x02030000
CACHE = RAM_BATTLE + shell.native_supreme_overlord.CACHE
HP, MAX_HP = 0x28, 0x2C
FLAGS, DAMAGE, MOVE = 0x0202427C, 0x020241F0, 0x020241EA
TYPE_EFFECT, DAMAGE_CMD = 0x09D4B6A5, 0x09D6043D
ABSORB, NORMAL, RESIST, WEAK = 0, 64, 32, 128


def fixture(image):
    runner = NativeFlowerTrickTests()
    runner.modified = image
    cpu, write = runner.cpu()
    for address, target in ((0x0203F014, 0x02035000), (0x020244A0, 0x02036000),
                            (0x02031008, 0x02037000), (0x02031004, 0x02037800),
                            (0x0203100C, 0x02038000)):
        write(address, target)
    write(0x0202406C, 4, '<B')
    write(0x02024076, 0x03020100)
    for i in range(4):
        slot = shell.MONS + i * 88
        write(slot, 1 if i % 2 == 0 else shell.SPECIES, '<H')
        for offset in range(2, 12, 2):
            write(slot + offset, 100, '<H')
        cpu.mem_write(slot + 0x18, bytes([6] * 8))
        write(slot + HP, 160, '<H')
        write(slot + MAX_HP, 160, '<H')
        write(slot + 0x2A, 50, '<B')
        write(0x0203F000 + 2 * i, shell.ABILITY if i % 2 else 8, '<H')
    return cpu


def type_result(cpu, move=33, movetype=0, *, target=1, live=True):
    put(cpu, MOVE, move, '<H')
    put(cpu, FLAGS, 0, '<B')
    put(cpu, 0x03007D00, int(live))
    result = call(cpu, TYPE_EFFECT, move, movetype, 0, target)
    return result, get(cpu, FLAGS, '<B') & 0xE


def cases(image):
    cpu = fixture(image)
    defender = shell.MONS + 88
    assert type_result(cpu) == (RESIST, 4)
    assert type_result(cpu, 2, 1) == (RESIST, 4)
    assert type_result(cpu, 122, 7) == (ABSORB, 8)
    assert type_result(cpu, 45) == (NORMAL, 0)
    put(cpu, defender + HP, 159, '<H')
    assert type_result(cpu) == (NORMAL, 0)
    assert type_result(cpu, 2, 1) == (WEAK, 2)
    put(cpu, defender + HP, 160, '<H')
    put(cpu, defender, 25, '<H')
    assert type_result(cpu, 2, 1) == (WEAK, 2)
    put(cpu, defender, shell.SPECIES, '<H')
    put(cpu, 0x0203F002, 377, '<H')
    assert type_result(cpu, 2, 1) == (WEAK, 2)
    put(cpu, 0x0203F002, shell.ABILITY, '<H')
    for breaker in (104, 335, 341):
        put(cpu, 0x0203F000, breaker, '<H')
        assert type_result(cpu, 2, 1) == (WEAK, 2), breaker
        put(cpu, defender + 0x2E, ability_shield.ITEM, '<H')
        assert type_result(cpu, 2, 1) == (RESIST, 4), breaker
        put(cpu, defender + 0x2E, 0, '<H')
    put(cpu, 0x0203F000, 8, '<H')
    put(cpu, RAM_BATTLE + 0x32, 0x40, '<B')
    assert type_result(cpu, 2, 1) == (WEAK, 2)
    put(cpu, RAM_BATTLE + 0x32, 0, '<B')

    put(cpu, CACHE, 0x5432, '<H')
    put(cpu, shell.COUNTER, 3, '<B')
    assert type_result(cpu, 2, 1, live=False) == (RESIST, 4)
    assert get(cpu, CACHE, '<H') == 0x5432
    assert type_result(cpu, 2, 1) == (RESIST, 4)
    assert get(cpu, CACHE, '<H') == 0x54B2
    put(cpu, defender + HP, 140, '<H')
    put(cpu, shell.MONS + 3 * 88 + HP, 140, '<H')
    put(cpu, shell.COUNTER, 2, '<B')
    assert type_result(cpu, 2, 1) == (RESIST, 4)
    assert type_result(cpu, 2, 1, live=False) == (WEAK, 2)
    assert type_result(cpu, 2, 1, target=3) == (WEAK, 2)
    put(cpu, shell.COUNTER, 1, '<B')
    assert type_result(cpu, 2, 1) == (RESIST, 4)
    assert type_result(cpu, 122, 7) == (ABSORB, 8)
    call(cpu, GBA_BASE + shell.RESET_SITE, 1, 0, 0, 0, end=GBA_BASE + shell.RESET_SITE + 8)
    assert get(cpu, CACHE, '<H') == 0x5432
    assert get(cpu, shell.COUNTER, '<B') == 0
    put(cpu, shell.COUNTER, 3, '<B')
    assert type_result(cpu, 2, 1) == (WEAK, 2)
    return ['neutral', 'weak', 'immune', 'status', 'injured', 'species', 'ability', 'breaker trio',
            'Ability Shield', 'Gastro Acid', 'AI preview', 'multi-hit latch', 'target isolation', 'action reset']


def damage(image, move, ability):
    cpu = fixture(image)
    put(cpu, MOVE, move, '<H')
    put(cpu, 0x0203F002, ability, '<H')
    put(cpu, 0x02024211, 1, '<B')
    put(cpu, 0x02024214, 0x0203C000)
    put(cpu, 0x03005D80, 0x12345678)
    call(cpu, DAMAGE_CMD)
    return {'damage': get(cpu, DAMAGE), 'effectiveness_flags': get(cpu, FLAGS, '<B') & 0xE}


def double_kick(game, ability, *, injured=False):
    game.restore(STATE.read_bytes())
    move = 24
    game.inject_script(b'\x79' + struct.pack('<HBHIIB', 25, 5, 0, 0, 0, 0) + b'\x02')
    game.run(28)
    game.inject_script(b'\x7B\0\0' + struct.pack('<H', move) + b'\x02')
    game.run(25)
    game.inject_script(b'\xB6' + struct.pack('<HBH', shell.SPECIES, 30, 0) + b'\xB7\x02')
    for frame in range(2900):
        game.run(1, (A,) if frame % 110 < 12 else ())
        if game.word(CALLBACK) == CHOOSE_ACTION and byte(game, PLAYER_INPUT) == 0x12:
            break
    else:
        raise AssertionError('Native action menu did not open')

    game.run(15)
    user, target = battle_mons(game)
    assert (halfword(game, user), halfword(game, target), halfword(game, user + 12)) == (25, shell.SPECIES, move)
    # Fix the match-up and prevent the wild defender from choosing Protect.
    max_hp = halfword(game, target + MAX_HP)
    seed_ram(game, user + 2, struct.pack('<H', 100))
    seed_ram(game, user + 6, struct.pack('<H', 150))
    seed_ram(game, 0x0203F002, struct.pack('<H', ability))
    seed_ram(game, target + 12, struct.pack('<4H', 150, 150, 150, 150))
    seed_ram(game, target + 0x24, bytes([40] * 4))
    seed_ram(game, target + HP, struct.pack('<H', max_hp - int(injured)))
    pulse(game, A)
    assert game.word(PLAYER_CONTROLLER) == CHOOSE_MOVE
    game.run(35)
    hp = [halfword(game, target + HP)]
    assert hp == [max_hp - int(injured)]
    hits = []
    for frame in range(1300):
        game.run(1, (A,) if frame % 55 in (0, 1) else ())
        if (halfword(game, CURRENT_MOVE), byte(game, ATTACKER), byte(game, TARGET)) == (move, 0, 1):
            new_hp = halfword(game, target + HP)
            if new_hp != hp[-1]:
                assert 0 < new_hp < hp[-1]
                hits.append(dict(damage=hp[-1] - new_hp, hp_before=hp[-1], hp_after=new_hp,
                                 remaining_hit_counter=byte(game, shell.COUNTER),
                                 effectiveness_flags=byte(game, FLAGS) & 0xE))
                hp.append(new_hp)
                if len(hits) == 2:
                    break
    assert [h['remaining_hit_counter'] for h in hits] == [2, 1]
    return hits


def mgba(image):
    with TemporaryDirectory(prefix='tera-shell-mgba-') as tmp:
        game = Session(image.resolve(), Path(tmp))
        try:
            original = double_kick(game, 377)
            shell_full = double_kick(game, shell.ABILITY)
            shell_injured = double_kick(game, shell.ABILITY, injured=True)
        finally:
            game.close()
    for row, full, injured in zip(original, shell_full, shell_injured, strict=True):
        assert (row['effectiveness_flags'], full['effectiveness_flags'], injured['effectiveness_flags']) == (2, 4, 2)
        assert full['damage'] < row['damage'] and full['damage'] < injured['damage']
    return dict(emulator='mGBA libretro', move=24, original=original, full_hp_shell=shell_full,
                injured_shell=shell_injured, user_save_loaded=False, user_save_written=False)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('image', type=Path)
    cli.add_argument('sha256')
    cli.add_argument('report', type=Path)
    args = cli.parse_args()
    image = args.image.read_bytes()
    assert sha256(image).hexdigest() == args.sha256
    checks = cases(image)
    outcomes = {}
    for move, flags in ((33, 0), (2, 2), (122, 8)):
        baseline = damage(image, move, 377)
        actual = damage(image, move, shell.ABILITY)
        assert baseline['effectiveness_flags'] == flags
        assert actual['effectiveness_flags'] == (8 if flags == 8 else 4)
        if flags != 8:
            assert 0 < actual['damage'] < baseline['damage']
        else:
            assert actual['damage'] == baseline['damage']
        outcomes[move] = dict(original=baseline, shell=actual)
    result = dict(status='pass', rom_sha256=args.sha256, cases=checks, damage=outcomes, double_kick=mgba(args.image))
    args.report.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result), flush=True)
