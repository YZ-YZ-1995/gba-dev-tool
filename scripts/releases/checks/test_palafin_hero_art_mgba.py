"""Check normal and shiny Hero Palafin sprites in the native battle menus."""

import struct

from gba_tool import gen9_assets, native_palafin_hero_art as art, native_zero_to_hero as hero

from test_milk_drink_mgba import seed_ram
from test_next36_mega_mgba import await_frames, gift
from test_next38_dudunsparce_art_mgba import choosing
from test_ogerpon_mask_art_mgba import DISPLAY_NAMES, set_shiny
from test_zero_to_hero_mgba import STATE

ZERO = gen9_assets.load_assets('SPECIES_PALAFIN_ZERO')['assets']
HERO = dict(zip(DISPLAY_NAMES, art.assets()))


def start(game, *, player=True, shiny=False, enemy_hero=False):
    game.restore(STATE.read_bytes())
    game.frame = 0
    game.run(3)
    if player:
        gift(game, hero.SPECIES, 39, 0)
        gift(game, 27, 19, 0)
        if shiny:
            set_shiny(game, hero.PLAYER, 0, species=hero.SPECIES)
        foe = 129
    else:
        gift(game, 25, 45, 0)
        foe = hero.SPECIES
    game.inject_script(b'\xb6' + struct.pack('<HBH', foe, 10 if player else 30, 0) + b'\x02')
    game.run(25)
    if not player and shiny:
        set_shiny(game, hero.ENEMY, 0, species=hero.SPECIES)
    game.inject_script(b'\xb7\x02')
    if enemy_hero:
        # Preload the saved battle bit for an already transformed enemy slot.
        await_frames(game, lambda: 0x02000000 <= game.word(hero.BATTLE) < 0x02040000,
                     350, 'native battle heap allocation')
        seed_ram(game, game.word(hero.BATTLE) + hero.STATE, struct.pack('<H', 64))
    game.run(330)
    await_frames(game, lambda: choosing(game), 2800, 'Palafin action menu', advance=True)
    game.run(35)
