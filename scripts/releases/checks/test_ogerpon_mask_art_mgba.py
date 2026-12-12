"""Compare all Ogerpon held-mask battle tiles and palettes in visible mGBA OAM."""

from gba_tool import native_ogerpon_masks as masks

from test_next37_ability_update_mgba import write
from test_next38_dudunsparce_art_mgba import PARTY, visible_battle_sprites
from test_next36_mega_mgba import GET_MON_DATA, SET_MON_DATA, call, party_cpu, put

ENEMY_PARTY, SPECIES = 0x02024744, masks.SPECIES
DISPLAY_NAMES = ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette')


def set_shiny(game, record, held_item, *, species=SPECIES):
    cpu = party_cpu(game.payload, game.read(record, 100), species, held_item)
    value = 0x0203C000
    put(cpu, value, 0)
    for field in (0, 1):
        call(cpu, SET_MON_DATA, PARTY, field, value)
    assert [call(cpu, GET_MON_DATA, PARTY, field, 0) for field in (0, 1, 11, 12)] == [
        0, 0, species, held_item,
    ]
    write(game, record, bytes(cpu.mem_read(PARTY, 100)))


def visible(game, oracle, sides):
    for _ in range(32):
        matches = visible_battle_sprites(game, oracle)
        if sides <= matches.keys():
            return matches
        game.run(4)
    raise AssertionError(f'Ogerpon art did not appear on {sides - matches.keys()}')
