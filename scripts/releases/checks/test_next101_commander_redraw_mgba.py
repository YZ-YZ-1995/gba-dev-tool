"""Follow a wet Dynamax double through the native redraw that exposed Tatsugiri."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_commander as commander
from gba_tool.adapters import encode_text
from research_next100_dondozo_damage_mgba import Session, WATERFALL, start_battle, write
from test_milk_drink_mgba import A, ATTACKER, CURRENT_MOVE, MONS, PLAYER_INPUT, RIGHT, SCRIPT, SPLASH, TARGET, byte, halfword
from test_native_mega_feraligatr_mgba import choosing
from test_next100_commander_visibility_mgba import BATTLER_IDS, SPRITES, visibility
from test_next38_dudunsparce_art_mgba import read_display
from test_next90_terastal_selection_mgba import SELECT, modes

HOOTHOOT, HIDDEN = 163, 2
DYNAMAX_TIMER, BATTLE_RECORD = 0x2B, 0x30
WEATHER, DISPLAYED = 0x020243CC, 0x02022E2C
MAX_AIRSTREAM, MAX_GEYSER = 798, 796
MISS_REDRAW = 0x082D8A54
RAIN_THREE = encode_text('雨一直在下。\n剩余回合数为3')


def drawn(game, battler, entries):
    sprite = byte(game, BATTLER_IDS + battler)
    assert sprite < 64
    tile_palette = halfword(game, SPRITES + 68*sprite + 4) & 0xF3FF
    return [[entry, attr1 & 0x1FF, attr0 & 0xFF] for entry, (attr0, attr1, attr2, _) in enumerate(entries)
            if attr0 & 0x0300 != 0x0200 and attr1 & 0x1FF < 240
            and attr0 & 0xFF < 112 and attr2 & 0xF3FF == tile_palette]


def oam(game):
    return tuple(struct.iter_unpack('<4H', read_display(game, 0x07000000)))


def guard_slot(game):
    record = bytearray(game.read(commander.PLAYER_PARTY, 100))
    struct.pack_into('<H', record, 46, SPLASH)
    record[53] = 40
    struct.pack_into('<H', record, 28, sum(struct.unpack_from('<24H', record, 32)) & 0xFFFF)
    write(game, commander.PLAYER_PARTY, bytes(record))
    write(game, MONS + 14, struct.pack('<H', SPLASH))
    write(game, MONS + 37, b'\x28')


def case(game, screenshots, *, reproduce=False):
    start_battle(game, WATERFALL, enemy=HOOTHOOT, enemy_level=1, commander_partner=True)
    assert halfword(game, MONS + 88*HIDDEN) == commander.COMMANDER
    context = game.word(commander.BATTLE)
    assert byte(game, context + commander.FORM_STATE) & 3 == 0
    initial = oam(game)
    assert all(drawn(game, battler, initial) for battler in (0, 1, 3))
    assert not drawn(game, HIDDEN, initial)

    frames, miss, first_show, rain_snapshot, geyser = 0, None, None, None, None
    rain_at = None

    def timers():
        return [(byte(game, context + battler*BATTLE_RECORD + DYNAMAX_TIMER) & 6) >> 1
                for battler in range(4)]

    def observe():
        nonlocal frames, miss, first_show, rain_snapshot, rain_at, geyser
        frames += 1
        assert game.word(commander.BATTLE) == context and byte(game, context + commander.STATE) == 0x14
        opponent = (byte(game, ATTACKER), byte(game, TARGET), halfword(game, CURRENT_MOVE), game.word(SCRIPT))
        if opponent == (3, HIDDEN, MAX_AIRSTREAM, MISS_REDRAW) and miss is None:
            miss = {'frame': game.frame, 'attacker': 3, 'target': HIDDEN, 'move': MAX_AIRSTREAM,
                    'script': hex(MISS_REDRAW), 'weather': halfword(game, WEATHER), 'timers': timers()}
        if opponent[0] == 0 and opponent[2] == MAX_GEYSER and halfword(game, WEATHER) & 7 and geyser is None:
            geyser = {'frame': game.frame, 'target': opponent[1], 'move': MAX_GEYSER}
        shown = visibility(game, HIDDEN)
        assert shown['healthbox'] == [False, False, False], (game.frame, shown)
        hardware = oam(game)
        hidden_oam = drawn(game, HIDDEN, hardware)
        if not reproduce:
            assert not shown['sprite'] and not hidden_oam, (game.frame, opponent, shown, hidden_oam)
        elif hidden_oam and first_show is None:
            first_show = {'frame': game.frame, 'sprite': shown['sprite'], 'hardware_oam': hidden_oam}
        if game.read(DISPLAYED, len(RAIN_THREE)) == RAIN_THREE:
            if rain_at is None:
                rain_at = game.frame
            if game.frame - rain_at >= 65 and rain_snapshot is None:
                others = {battler: drawn(game, battler, hardware) for battler in (0, 3)}
                assert all(others.values()) and all(timers()[battler] > 0 for battler in (0, 3))
                assert halfword(game, MONS+88+40) == 0 and halfword(game, WEATHER) & 7
                rain_snapshot = {'frame': game.frame, 'rain_turns_left': 3, 'timers': timers(),
                                 'visible_host_and_foe': others, 'commander_oam': hidden_oam,
                                 'commander_healthbox': shown['healthbox']}
                if screenshots is not None:
                    filename = 'commander-rain-3-before.png' if reproduce else 'commander-rain-3-fixed.png'
                    game.screenshot(screenshots / filename)
                    rain_snapshot['screenshot'] = filename

    def advance(count, keys=()):
        for _ in range(count):
            game.run(1, keys)
            observe()

    def press(button, wait):
        advance(4, (button,))
        advance(wait)

    turns = []
    for turn in range(1, 4):
        if turn == 2:
            guard_slot(game)
        for _ in range(4):
            press(A, 35)
            if byte(game, PLAYER_INPUT) == 0x14:
                break
        else:
            raise AssertionError(('Move menu did not open', turn, game.frame))
        if turn == 1:
            press(SELECT, 25)
            assert modes(game) == 3
        else:
            press(RIGHT, 25)
        press(A, 1)
        for step in range(6500):
            if choosing(game) and step > 5:
                break
            advance(1, (A,) if step % 50 < 4 else ())
        else:
            raise AssertionError(('Next action menu did not open', turn, game.frame))
        advance(38)
        hardware = oam(game)
        assert all(drawn(game, battler, hardware) for battler in (0, 3))
        turns.append({'turn': turn, 'frame': game.frame, 'timers': timers(),
                      'commander_oam': drawn(game, HIDDEN, hardware)})
    assert miss and geyser and rain_snapshot, (miss, geyser, rain_snapshot)
    assert bool(first_show) == reproduce
    assert turns[-1]['timers'] == [0, 0, 0, 0]
    return {'frames_checked': frames, 'opponent_miss': miss, 'geyser': geyser, 'rain_three': rain_snapshot,
            'action_menus': turns, 'reproduced_oam': first_show}


def verify(image: Path, digest: str, *, screenshots: Path | None = None, reproduce=False):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='next101-commander-redraw-') as temporary:
        directory = Path(temporary)
        isolated = directory / 'fixture.gba'
        isolated.write_bytes(payload)
        game = Session(isolated, directory)
        try:
            outcome = case(game, screenshots, reproduce=reproduce)
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro',
            'user_save_used': False, **outcome}
