"""Check real Commander sprites and healthboxes, including the host faint lifecycle."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_commander as commander, native_tatsugiri_pose as poses
from release_tools import ARTIFACTS
from research_ue56_warp import Session
from test_milk_drink_mgba import A, byte, halfword, pulse, seed_ram
from test_ogerpon_mask_summary_mgba import B, DOWN, MAIN, PARTY_SCREEN, START, key

STATE_FILE = ARTIFACTS / 'emulator/geometry-night-warp-1/after.state'
ENEMY, PLAYER_INPUT, SELECT_ACTION = 0x02024744, 0x02023064, 0x0803BE75
BATTLER_IDS, SPRITES = 0x020241E4, 0x02020630
SPLASH, TACKLE, MAGIKARP = 150, 33, 129


def healthbox_ids(game, battler):
    main = byte(game, commander.HEALTHBOX_IDS + battler)
    assert main < 64
    sprite = SPRITES + 68 * main
    ids = (main, halfword(game, sprite + 6), halfword(game, sprite + 0x38))
    assert all(0 <= ident < 64 for ident in ids)
    return ids


def visibility(game, battler):
    def shown(ident):
        flags = byte(game, SPRITES + 68 * ident + 0x3E)
        assert flags & 1, (ident, flags)
        return not flags & 4

    body = byte(game, BATTLER_IDS + battler)
    assert body < 64
    return {'sprite': shown(body), 'healthbox': [shown(ident) for ident in healthbox_ids(game, battler)]}


def bound_battle(game, host, pose):
    game.restore(STATE_FILE.read_bytes())
    hidden = host ^ 2
    for species in (commander.HOST, commander.COMMANDER, 25):
        game.inject_script(b'\x79' + struct.pack('<HBHIIB', species, 5, 0, 0, 0, 0) + b'\x02')
        game.run(28)
    if host == 2:
        first, second = (game.read(commander.PLAYER_PARTY + 100 * i, 100) for i in range(2))
        seed_ram(game, commander.PLAYER_PARTY, second + first)
    if pose:
        pointer = commander.PLAYER_PARTY + 100 * (hidden >> 1)
        mon = bytearray(game.read(pointer, 100))
        assert struct.unpack_from('<H', mon, 32)[0] == commander.COMMANDER
        struct.pack_into('<H', mon, poses.STORAGE, poses.TAG + pose)
        struct.pack_into('<H', mon, 28, sum(struct.unpack_from('<24H', mon, 32)) & 0xFFFF)
        seed_ram(game, pointer, bytes(mon))
    for i in range(4):
        game.inject_script(b'\x7b' + struct.pack('<BBH', host >> 1, i, SPLASH) + b'\x02')
        game.run(25)
    game.inject_script(b'\xb6' + struct.pack('<HBH', MAGIKARP, 5, 0) + b'\xb7\x02')
    seeded = False
    action_input = PLAYER_INPUT + 0x200 * host
    for frame in range(2900):
        game.run(1, (A,) if frame % 110 < 12 else ())
        if not seeded and not byte(game, commander.COUNT) and halfword(game, ENEMY + 32) == MAGIKARP:
            seed_ram(game, commander.FLAGS, struct.pack('<I', game.word(commander.FLAGS) | 1))
            seed_ram(game, ENEMY + 100, game.read(ENEMY, 100))
            seeded = True
        if game.word(0x03005D04) == SELECT_ACTION and byte(game, action_input) == 0x12:
            break
    else:
        raise AssertionError('Native Commander action menu did not appear')
    state = game.word(commander.BATTLE) + commander.STATE
    assert seeded and byte(game, commander.COUNT) == 4
    assert byte(game, state) == (1 << (host + 4)) | (1 << hidden), (
        host, pose, byte(game, state),
        [halfword(game, commander.MONS + battler * 88) for battler in range(4)],
    )
    assert (byte(game, game.word(commander.BATTLE) + commander.FORM_STATE) >> (2 * host)) & 3 == pose
    game.run(24)
    return state


def check_bound(game, hidden):
    shown = {'sprite': True, 'healthbox': [True, True, True]}
    view = [visibility(game, battler) for battler in range(4)]
    for battler, part in enumerate(view):
        assert part == (shown if battler != hidden else {'sprite': False, 'healthbox': [False, False, False]}), (
            hidden, battler, view)
    return view


def faint_host(game, host, state):
    seed_ram(game, commander.MONS + 88 * host + 0x28, b'\x01\0')
    for battler in (1, 3):
        mon = commander.MONS + 88 * battler
        seed_ram(game, mon + 0xC, struct.pack('<4H', *([TACKLE] * 4)))
        seed_ram(game, mon + 0x24, bytes([30] * 4))
    hidden = host ^ 2
    for frame in range(3500):
        # Isolate the release path from the wild AI's random target selection.
        if (byte(game, commander.ATTACKER) & 1 and halfword(game, commander.CURRENT_MOVE) == TACKLE
                and byte(game, commander.TARGET) == hidden):
            seed_ram(game, commander.TARGET, bytes((host,)))
        game.run(1, (A,) if frame % 40 in (8, 9, 10) else ())
        if byte(game, state) == 0 and visibility(game, hidden)['sprite']:
            assert halfword(game, commander.MONS + 88 * host + 0x28) == 0
            assert visibility(game, hidden) == {'sprite': True, 'healthbox': [True, True, True]}
            return visibility(game, hidden)
    raise AssertionError('Commander did not reappear after its host fainted')


def verify(image: Path, digest: str, *, screenshots: Path | None = None):
    data = image.read_bytes()
    assert sha256(data).hexdigest() == digest
    cases = []
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='next100-commander-') as temporary:
        directory = Path(temporary)
        isolated = directory / 'fixture.gba'
        isolated.write_bytes(data)
        game = Session(isolated, directory)
        try:
            for host, pose in ((0, 0), (2, 1), (0, 2)):
                hidden = host ^ 2
                state = bound_battle(game, host, pose)
                initial = check_bound(game, hidden)
                before_menu = game.state()
                if screenshots is not None:
                    game.screenshot(screenshots / f'commander-bound-{host}-{pose}.png')
                pulse(game, START)
                check_bound(game, hidden)
                pulse(game, START)
                check_bound(game, hidden)
                key(game, DOWN)
                key(game, A)
                assert game.word(MAIN) == PARTY_SCREEN
                key(game, B)
                game.run(80)
                assert game.word(MAIN) != PARTY_SCREEN
                check_bound(game, hidden)
                game.restore(before_menu)
                released = faint_host(game, host, state)
                if screenshots is not None:
                    game.screenshot(screenshots / f'commander-released-{host}-{pose}.png')
                cases.append({'host': host, 'commander': hidden, 'pose': pose, 'bound': initial,
                              'hidden_on_menu_return': True, 'released_after_host_faint': released})
        finally:
            game.close()
    assert image.read_bytes() == data
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA', 'cases': cases,
            'user_save_loaded': False, 'user_save_written': False}
