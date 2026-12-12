"""Play next90's ordinary and Stellar activations through the native menus."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_terastal as tera, native_terastal_items as items
from gba_tool.native_mega_feraligatr import INDEXES, MEGA, MONS, PLAYER
from research_ue56_warp import Session
from test_milk_drink_mgba import ATTACKER, CALLBACK, CHOOSE_ACTION, CURRENT_MOVE, PLAYER_INPUT, byte, halfword, seed_ram
from test_native_mega_feraligatr_mgba import choosing, pulse
from test_next36_mega_mgba import CONFIRM, STATE, TOGGLE_MEGA, await_frames, gift, open_move_menu
from test_zero_to_hero_mgba import run_switch

BLAST, SPLASH = 938, 150
TARGET = MONS + 88
FIRE, STELLAR, NONE = 11, tera.STELLAR + 1, 0


def _begin(game, assigned, opponent):
    game.restore(STATE.read_bytes())
    gift(game, 25, 15)
    gift(game, 27, 30)
    for slot, value in ((0, assigned), (1, FIRE)):
        assert byte(game, PLAYER + 100 * slot + items.BOX_FIELD) == 0
        if value:
            seed_ram(game, PLAYER + 100 * slot + items.BOX_FIELD, bytes((items.TAG + value,)))
    game.inject_script(b'\x7b\0\0' + struct.pack('<H', BLAST) + b'\x02')
    game.run(25)
    game.inject_script(b'\xb6' + struct.pack('<HBH', opponent, 60, 0) + b'\xb7\x02')
    for frame in range(2900):
        game.run(1, (CONFIRM,) if frame % 110 < 12 else ())
        if game.word(CALLBACK) == CHOOSE_ACTION and byte(game, PLAYER_INPUT) == 0x12:
            break
    else:
        raise AssertionError('Initial action menu did not open')
    game.run(15)
    seed_ram(game, MONS + 2, struct.pack('<4H', 180, 100, 350, 55))
    for offset in (0x28, 0x2C):
        seed_ram(game, MONS + offset, struct.pack('<H', 999))
    seed_ram(game, TARGET + 2, struct.pack('<H', 1))
    seed_ram(game, TARGET + 4, struct.pack('<4H', 65, 40, 100, 160))
    seed_ram(game, TARGET + 12, struct.pack('<4H', *([SPLASH] * 4)))
    seed_ram(game, TARGET + 0x24, bytes([40] * 4))


def _case(game, assigned, opponent):
    _begin(game, assigned, opponent)
    before = game.read(MONS + 0x21, 2)
    assert before == b'\x0d\x0d'
    state = game.word(tera.BATTLE_POINTER) + tera.TERA_STORAGE_START
    assert game.read(state, 32) == bytes(32)
    open_move_menu(game)
    game.run(35)
    pending = game.word(MEGA)
    pulse(game, TOGGLE_MEGA, 35)
    assert byte(game, pending) & 7 == (5 if assigned else 0), assigned
    seed_ram(game, 0x03005D80, struct.pack('<I', 0x12345678))
    before_hp = halfword(game, TARGET + 0x28)
    pulse(game, CONFIRM, 20)
    await_frames(game, lambda: halfword(game, CURRENT_MOVE) == BLAST and byte(game, ATTACKER) == 0,
                 1800, 'Terastal move execution', advance=True)
    assert game.read(state, 2) == (bytes((1, assigned)) if assigned else b'\0\0')
    assert game.read(MONS + 0x21, 2) == (b'\x0a\x0a' if assigned == FIRE else before)
    await_frames(game, lambda: halfword(game, TARGET + 0x28) < before_hp, 1300, 'Tera Blast damage', advance=True)
    hp = halfword(game, TARGET + 0x28)
    assert hp < before_hp
    stages = [byte(game, MONS + offset) for offset in (0x19, 0x1C)]
    assert stages == ([5, 5] if assigned == STELLAR else [6, 6]), (assigned, stages)
    result = {'assigned': assigned, 'damage': before_hp - hp, 'attack_stages': stages}
    if assigned == FIRE:
        await_frames(game, lambda: choosing(game), 1600, 'end of Tera Blast turn', advance=True)
        game.run(25)
        run_switch(game, 1)
        assert halfword(game, INDEXES) == 1 and game.read(MONS + 0x21, 2) == b'\x04\x04'
        open_move_menu(game)
        pulse(game, TOGGLE_MEGA, 30)
        assert byte(game, pending) & 7 == 0
        pulse(game, 0, 20)
        await_frames(game, lambda: choosing(game), 300, 'return to the action menu')
        run_switch(game, 0)
        assert halfword(game, INDEXES) == 0 and game.read(MONS + 0x21, 2) == b'\x0a\x0a'
        assert byte(game, PLAYER + items.BOX_FIELD) == items.TAG + FIRE
        result.update(switch_restored=True, second_party_member_blocked=True)
    return result


def verify(image, digest):
    assert sha256(image.read_bytes()).hexdigest() == digest
    with TemporaryDirectory(prefix='next90-tera-battle-') as folder:
        game = Session(image, Path(folder))
        try:
            cases = [_case(game, assigned, 143) for assigned in (NONE, FIRE, STELLAR)]
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'cases': cases, 'emulator': 'mGBA'}
