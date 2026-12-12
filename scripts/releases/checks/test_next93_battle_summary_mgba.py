"""Check the exact front tiles and palette in the native battle summary."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_mega_profile_art as mega
from gba_tool import native_mega_raichu_art as raichu, native_mega_tatsugiri_art as tatsugiri
from gba_tool import native_mega_tatsugiri as tatsugiri_mega, native_tatsugiri_pose_art as poses
from gba_tool.item_numbering import current_id
from gba_tool.rom import RomImage
from research_ue56_warp import Session
from test_mega_baxcalibur_art_mgba import run_case, start as start_mega
from test_mega_profile_art_mgba import ordinary_assets
from test_native_mega_feraligatr_mgba import PARTY, pulse, snapshot
from test_native_mega_greninja_mgba import choose_fight, wait_for_action
from test_native_mega_meganium_mgba import field_ready
from test_next36_mega_mgba import await_frames, gift
from test_next37_ability_update_mgba import write
from test_next87_mega_abilities import _battle_summary
from test_ogerpon_mask_art_mgba import DISPLAY_NAMES
from test_ogerpon_mask_summary_mgba import A, DOWN, MAIN, SUMMARY_SCREEN, key, open_summary, visible
from test_palafin_hero_art_mgba import HERO, ZERO, start
from test_rare_evolution_art_mgba import identify
from test_zero_to_hero_mgba import RIGHT, run_switch


CASES = {
    538: ('席多蓝恩', (10, 8), 18),
    544: ('达克莱伊', (17, 17), 123),
    967: ('基格尔德（完全体）', (16, 4), 211),
    854: ('玛机雅娜', (8, 23), 220),
    1075: ('捷拉奥拉', (13, 13), 10),
}


def portrait(game, assets, shiny, *, single=False):
    game.run(40)
    if single:
        for button in (DOWN, A, A, A):
            key(game, button)
        assert game.word(MAIN) == SUMMARY_SCREEN
    else:
        _battle_summary(game)
    return visible(game, assets, shiny)


def palafin(game, shiny):
    base = tuple(ZERO[name] for name in DISPLAY_NAMES)
    hero = tuple(HERO[name] for name in DISPLAY_NAMES)
    start(game, shiny=shiny)
    checkpoint = game.state()
    ordinary = portrait(game, base, shiny)
    game.restore(checkpoint)
    assert run_switch(game, 1)['hero_mask'] == 1
    checkpoint = game.state()
    _battle_summary(game)
    key(game, DOWN)
    benched = visible(game, hero, shiny)
    game.restore(checkpoint)
    assert run_switch(game, 0)['hero_mask'] == 1
    checkpoint = game.state()
    evolved = portrait(game, hero, shiny)
    game.restore(checkpoint)
    game.run(40)
    for button in (DOWN, RIGHT, A):
        key(game, button)
    await_frames(game, lambda: field_ready(game),
                 2000, 'Palafin return to field', advance=True)
    open_summary(game)
    restored = visible(game, base, shiny)
    return {'shiny': shiny, 'ordinary': ordinary, 'benched_hero': benched,
            'hero': evolved, 'after_battle': restored}


def reserve_mega(game, species, stone, base, transformed, shiny, *, tag=0):
    start_mega(game, shiny, species=species, stone=stone, tag=tag)
    gift(game, species, 12, stone)
    identify(game, PARTY + 100, species, tag, shiny)
    write(game, PARTY + 44, struct.pack('<4H4B', *([150] * 4), *([20] * 4)))
    game.inject_script(b'\x44' + struct.pack('<HH', 120, 1) + b'\x02')
    game.run(25)
    game.inject_script(b'\xB6' + struct.pack('<HBH', 129, 2, 0) + b'\xB7\x02')
    game.run(330)
    wait_for_action(game)
    choose_fight(game)
    pulse(game, 3)
    assert bytes.fromhex(snapshot(game)['mega'])[0] & 7 == 4
    pulse(game, A, 1)
    await_frames(game, lambda: bool(bytes.fromhex(snapshot(game)['mega'])[1] & 4),
                 4000, 'Reserve test Mega commit', advance=True)
    wait_for_action(game)
    game.run(40)
    checkpoint = game.state()
    active = portrait(game, transformed, shiny)
    game.restore(checkpoint)
    run_switch(game, 1)
    checkpoint = game.state()
    ordinary = portrait(game, base, shiny)
    key(game, DOWN)
    benched = visible(game, transformed, shiny)
    game.restore(checkpoint)
    run_switch(game, 0)
    checkpoint = game.state()
    returned = portrait(game, transformed, shiny)
    game.restore(checkpoint)
    game.run(40)
    for button in (DOWN, RIGHT, A):
        key(game, button)
    await_frames(game, lambda: field_ready(game), 2000, 'Mega return to field', advance=True)
    open_summary(game)
    restored = visible(game, base, shiny)
    return {'species': species, 'stone': stone, 'shiny': shiny, 'active': active, 'benched': benched,
            'same_species_untransformed': ordinary, 'returned': returned, 'after_battle': restored}


def verify(image, digest):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    rom = RomImage(payload)
    profiles = []
    with TemporaryDirectory(prefix='next93-battle-summary-') as name:
        game = Session(image, Path(name))
        try:
            for species in CASES:
                base, transformed = ordinary_assets(payload, species), mega.assets(species)
                stone = current_id(rom, mega.PROFILES[species]['stone'])
                for shiny in (False, True):
                    run_case(game, shiny, base, transformed, species=species, stone=stone)
                    active = portrait(game, transformed, shiny, single=True)
                    profiles.append({'species': species, 'shiny': shiny, 'active': active})
            heroes = [palafin(game, shiny) for shiny in (False, True)]
            heatran = 538
            reserve = [
                reserve_mega(game, heatran, current_id(rom, mega.PROFILES[heatran]['stone']),
                             ordinary_assets(payload, heatran), mega.assets(heatran), False),
                reserve_mega(game, raichu.SPECIES, current_id(rom, raichu.STONE_Y),
                             ordinary_assets(payload, raichu.SPECIES), raichu.assets(raichu.STONE_Y), True),
                reserve_mega(game, poses.SPECIES, current_id(rom, tatsugiri_mega.STONE),
                             poses.assets()[0], tatsugiri.assets()[0], True, tag=tatsugiri.poses.TAG + 1),
            ]
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'mega': profiles, 'palafin': heroes, 'mega_reserve': reserve}
