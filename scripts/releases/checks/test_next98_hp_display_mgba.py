"""Check four-digit HP in the native party, detailed stats and battle screens."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from test_milk_drink_mgba import COUNT, begin_battle, byte, pulse
from test_next36_mega_mgba import PARTY, STATE, await_frames, gift
from test_next37_ability_update_mgba import Session, write
from test_next37_dex_text_mgba import frame
from test_native_mega_feraligatr_mgba import MONS, choosing
from test_ogerpon_mask_summary_mgba import A, DOWN, MAIN, PARTY_SCREEN, START, SUMMARY_SCREEN, key

VALUES = {
    'wide': ((1001, 1105), (1003, 1205)),
    'threshold': ((999, 1000), (75, 99)),
}
CROPS = {
    'outside_party': (35, 60, 87, 73),
    'outside_bench': (187, 20, 238, 32),
    'summary_stats': (129, 57, 176, 71),
    'battle_hud': (167, 96, 227, 106),
    'battle_party': (35, 60, 87, 73),
    'battle_bench': (187, 20, 238, 32),
}
DOUBLE_CROPS = ((170, 75, 225, 85), (182, 100, 239, 111))
DOUBLE_NUMBERS = ('9b73a44468df78a1ccfff72f1904e7bf59f58ebaed340e7ecceec5700bdea04d',
                  'e1efc678cdf0124c82d2a507ed4b9ad6b9b13d0cd0b280e1415388cc7d238b04')
DOUBLE_BARS = ('d201dcc240b886e42e80944a6fdd1ff1755c2ff52357ab2116d35787b2c778c2',
               '5567421fb827d70c0c24688a86165c96d34c102bf4f1809a063d8764eb2e0e8d')

EXPECTED = {
    'wide': {
        'outside_party': 'f88294db7851874b1d9e469ef624de402f415292dbbb84775d2dbe2ca1aadb69',
        'outside_bench': 'eae7680bfaa5564e8e94dd0507c3532a6395a6e70e9618779b7478891f3f8bbb',
        'summary_stats': '09574d3b18862ac478f968f9f29fbac972858b43d3d52faa8790445c12089180',
        'battle_hud': '023d403469c9a22a0141c641a094e5f6166431f4e93917805a773f14cdaf71e4',
        'battle_party': 'f88294db7851874b1d9e469ef624de402f415292dbbb84775d2dbe2ca1aadb69',
        'battle_bench': 'eae7680bfaa5564e8e94dd0507c3532a6395a6e70e9618779b7478891f3f8bbb',
    },
    'threshold': {
        'outside_party': 'b64a2536f41bb167dca49ca729e28094c44be15954a7664d881cb7deb1fc82c5',
        'outside_bench': '4b8c84e6354a3a61123c151904a8b950ed675837d3d903925745979f4d255237',
        'summary_stats': '2e782f82d171fad290f614777445ba501aa04a30045c9e1ff5b46c48ebe9f6b3',
        'battle_hud': '2efd4c91d4012bf3f378bd110ed59349df0b6815fecf2a2b41133fb4031462d2',
        'battle_party': 'b64a2536f41bb167dca49ca729e28094c44be15954a7664d881cb7deb1fc82c5',
        'battle_bench': '4b8c84e6354a3a61123c151904a8b950ed675837d3d903925745979f4d255237',
    },
}


def _observe(game, values, *, in_battle):
    game.restore(STATE.read_bytes())
    game.run(3)
    gift(game, 25, 30)
    gift(game, 27, 30)

    def seed():
        for slot, pair in enumerate(values):
            write(game, PARTY+86+slot*100, struct.pack('<2H', *pair))
        if in_battle:
            write(game, MONS+40, struct.pack('<H', values[0][0]))
            write(game, MONS+44, struct.pack('<H', values[0][1]))

    seed()
    if in_battle:
        game.inject_script(b'\xB6'+struct.pack('<HBH', 129, 10, 0)+b'\xB7\x02')
        # The battle setup copies and recalculates both records before drawing the HUD.
        for _ in range(330):
            seed()
            game.run(1)
        await_frames(game, lambda: choosing(game), 2100, 'initial HP healthbox', advance=True)
        game.run(60)
        assert game.read(MONS+40, 2) == struct.pack('<H', values[0][0])
        assert game.read(MONS+44, 2) == struct.pack('<H', values[0][1])
        hud = frame(game)
        key(game, DOWN)
        key(game, A)
        assert game.word(MAIN) == PARTY_SCREEN
        party = frame(game)
        return {'battle_hud': hud, 'battle_party': party, 'battle_bench': party}

    game.inject_script(b'\x29\x60\x08\x02')
    game.run(3)
    key(game, START)
    key(game, A)
    assert game.word(MAIN) == PARTY_SCREEN
    party = frame(game)
    key(game, A)
    key(game, A)
    assert game.word(MAIN) == SUMMARY_SCREEN
    key(game, 7)
    return {'outside_party': party, 'outside_bench': party, 'summary_stats': frame(game)}


def observe(game, values):
    return _observe(game, values, in_battle=False) | _observe(game, values, in_battle=True)


def hashes(screens):
    return {key: sha256(screen.crop(CROPS[key]).tobytes()).hexdigest() for key, screen in screens.items()}


def _doubles(game, screenshots):
    begin_battle(game, STATE.read_bytes(), double=True, ally_move=150)
    assert byte(game, COUNT) == 4
    for slot, (hp, maximum) in enumerate(VALUES['wide']):
        write(game, PARTY+86+slot*100, struct.pack('<2H', hp, maximum))
        write(game, MONS+40+slot*176, struct.pack('<H', hp))
        write(game, MONS+44+slot*176, struct.pack('<H', maximum))
    observations = {}
    for label, expected in (('numbers', DOUBLE_NUMBERS), ('bars', DOUBLE_BARS)):
        pulse(game, START)
        game.run(60)
        screen = frame(game)
        actual = tuple(sha256(screen.crop(crop).tobytes()).hexdigest() for crop in DOUBLE_CROPS)
        assert actual == expected, (label, actual)
        observations[label] = actual
        if screenshots is not None:
            screen.save(screenshots / f'hp-doubles-{label}.png')
    return observations


def verify(image, digest, *, screenshots=None):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    results = {}
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='next98-hp-display-') as directory:
        folder = Path(directory)
        fixture = folder / 'isolated.gba'
        fixture.write_bytes(payload)
        game = Session(fixture, folder)
        try:
            for label, values in VALUES.items():
                screens = observe(game, values)
                actual = hashes(screens)
                assert actual == EXPECTED[label], (label, actual)
                if screenshots is not None:
                    for screen_name in ('outside_party', 'summary_stats', 'battle_hud', 'battle_party'):
                        screens[screen_name].save(screenshots / f'hp-{label}-{screen_name}.png')
                results[label] = {'hp_pairs': values, 'crops': actual}
            doubles = _doubles(game, screenshots)
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'displays': results, 'doubles_display': doubles, 'user_save_used': False}
