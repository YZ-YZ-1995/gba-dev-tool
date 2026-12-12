"""Check the installed M-D Commander targeting branch on native ARM code."""

import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool import champions_md_commander as rules, native_commander as commander
from gba_tool.rom import GBA_BASE
from test_next100_commander_visibility_mgba import (
    A, SPLASH, TACKLE, Session, bound_battle, byte, halfword, seed_ram,
)
from test_next36_mega_mgba import open_move_menu
from test_native_revival_blessing import call, get, put
from test_native_tera_shell import fixture
from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R7


def verify(image):
    installation = rules.verify(image)
    cpu = fixture(image)
    battle = 0x02030000
    put(cpu, commander.BATTLE, battle)
    cpu.reg_write(UC_ARM_REG_R4, commander.ATTACKER)
    cpu.reg_write(UC_ARM_REG_R5, commander.CURRENT_MOVE)
    put(cpu, commander.CURRENT_MOVE, 33, '<H')
    cases = []
    for host, attacker, kind, bound, expected, fails in (
        (0, 1, 0, True, 0, False),
        (2, 3, 4, True, 2, False),
        (1, 0, 0, True, 1, False),
        (3, 2, 0, True, 3, False),
        (0, 0, 0, True, 2, True),
        (2, 2, 0, True, 0, True),
        (0, 1, 8, True, 2, False),
        (0, 1, 0, False, 2, False),
    ):
        target = host ^ 2
        put(cpu, commander.ATTACKER, attacker, '<B')
        put(cpu, commander.TARGET, target, '<B')
        put(cpu, battle + commander.STATE, (1 << target) | (1 << (host + 4)) if bound else 0, '<B')
        cpu.reg_write(UC_ARM_REG_R7, kind)
        resume = rules.ASSIGN_SCRIPT if fails else rules.SELECT_SCRIPT
        value = call(cpu, GBA_BASE + rules.HOOK, end=resume)
        assert get(cpu, commander.TARGET, '<B') == expected
        assert value == (GBA_BASE + installation['runtime'] + installation['bytes'] - len(rules.FAIL_SCRIPT)
                         if fails else 33)
        cases.append({'host': host, 'attacker': attacker, 'kind': kind, 'bound': bound,
                      'selected': target, 'resolved': expected, 'failed': fails})
    return {'status': 'pass', 'cases': cases, **installation}


def verify_mgba(image):
    with TemporaryDirectory(prefix='next108-commander-') as temporary:
        folder = Path(temporary)
        path = folder / 'isolated.gba'
        path.write_bytes(image)
        game = Session(path, folder)
        try:
            return {'status': 'pass', 'cases': [_play_turn(game, actor) for actor in (1, 0)],
                    'user_save_loaded': False, 'user_save_written': False}
        finally:
            game.close()


def _play_turn(game, actor):
    host, hidden = 0, 2
    state = bound_battle(game, host, 0)
    for battler in (host, 1, 3):
        move = TACKLE if battler == actor else SPLASH
        seed_ram(game, commander.MONS + 88 * battler + 12,
                 struct.pack('<4H4B', *([move] * 4), *([32] * 4)))
    if actor == host:
        record = bytearray(game.read(commander.PLAYER_PARTY, 100))
        struct.pack_into('<4H4B', record, 44, *([TACKLE] * 4), *([32] * 4))
        struct.pack_into('<H', record, 28, sum(struct.unpack_from('<24H', record, 32)) & 0xFFFF)
        seed_ram(game, commander.PLAYER_PARTY, bytes(record))

    def hp():
        return [halfword(game, commander.MONS + 88 * battler + 40) for battler in range(4)]

    before = hp()
    open_move_menu(game)
    for frame in range(2300):
        # Supply the controller's selected slot. The game resolves gBattlerTarget itself.
        seed_ram(game, game.word(0x0202449C) + 12 + actor, bytes((hidden,)))
        game.run(1, (A,) if frame % 38 < 4 else ())
        after = hp()
        failed = bool(byte(game, commander.RESULT) & 0x20)
        if (byte(game, commander.ATTACKER) == actor and halfword(game, commander.CURRENT_MOVE) == TACKLE
                and (after != before or failed)):
            assert byte(game, state) == 0x14
            resolved = byte(game, commander.TARGET)
            if actor == host:
                assert failed and resolved == hidden and after == before
            else:
                assert not failed and resolved == host and after[0] < before[0] and after[1:] == before[1:]
            return {'attacker': actor, 'selected': hidden, 'resolved': resolved, 'failed': failed,
                    'hp_loss': [old - new for old, new in zip(before, after, strict=True)]}
    raise AssertionError('M-D Commander mGBA turn did not finish')
