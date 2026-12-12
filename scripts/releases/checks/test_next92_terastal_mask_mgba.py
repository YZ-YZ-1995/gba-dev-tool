"""Check the persistent on-field mask, untouched allies, and native palette restoration."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import gen9_assets, native_terapagos_stellar_art as stellar_art, native_terastal_mask as mask
from gba_tool.native_terapagos_art import assets as terastal_assets
from gba_tool.native_terastal_items import BOX_FIELD, TAG
from gba_tool.native_terastal_selection import GIMMICKS, SELECT_TERA
from gba_tool.reference_data import UE55_TYPES
from research_ue56_warp import Session, rgb_frame
from test_milk_drink_mgba import (
    A, CHOOSE_MOVE, CHOOSE_TARGET, PARTY_MON_SIZE, PLAYER_CONTROLLER, SPLASH, battle_mons, begin_battle, seed_ram,
)
from test_next36_mega_mgba import await_frames, gift, open_move_menu
from test_next38_dudunsparce_art_mgba import (
    MONS, PARTY, SPECIES, SPECIES_SYMBOL, STATE, choosing, read_display, visible_battle_sprites,
)
from test_next90_terastal_selection_mgba import SELECT, modes, tera_state
from test_ogerpon_mask_art_mgba import DISPLAY_NAMES, set_shiny
from test_zero_to_hero_mgba import pulse, run_switch

REGULAR = UE55_TYPES['ICE'] + 1
TERAPAGOS = 1318


def _init(game, encoded, species, shiny):
    game.restore(STATE.read_bytes())
    game.run(3)
    for party_member in (species, SPECIES):
        gift(game, party_member, 10)
        game.run(25)
    game.inject_script(b'\x7B' + struct.pack('<BBH', 0, 0, SPLASH) + b'\x02')
    game.run(25)
    if shiny:
        set_shiny(game, PARTY, 0, species=species)
    seed_ram(game, PARTY + BOX_FIELD, bytes((TAG + encoded,)))
    game.inject_script(b'\xB6' + struct.pack('<HBH', SPECIES, 6, 0) + b'\xB7\x02')
    await_frames(game, lambda: choosing(game), 3200, 'crystal battle action menu', advance=True)
    game.run(35)
    foe = MONS + 88
    seed_ram(game, foe + 12, struct.pack('<4H', *([SPLASH] * 4)))
    seed_ram(game, foe + 0x24, bytes([40] * 4))


def _settle(game):
    await_frames(game, lambda: choosing(game), 3800, 'post-crystal action menu', advance=True)
    game.run(15)


def _palette(game, originals, encoded=0, shiny=False, *, soft=False):
    palette_name = 'shiny' if shiny else 'normal'
    for _ in range(60):
        frame = game.read(mask.FRAME, 1)[0]
        if 3 <= (frame & 15) < 14:
            desired = originals[f'{palette_name}_palette']
            if encoded:
                desired = mask.palette_mask(desired, encoded, frame, soft=soft)
            oracle = {**originals, f'{palette_name}_palette': desired}
            # Test sprite tile bytes and the entire processed OBJ palette together.
            matches = visible_battle_sprites(game, oracle)
            if 'back' in matches and matches['back']['palette'] == palette_name:
                return matches['back'], sha256(desired).hexdigest()
        game.run(1)
    raise AssertionError(('active sprite tiles or palette differ', encoded, shiny))


def _field_image(game):
    from PIL import Image

    return Image.frombytes('RGB', (240, 160), rgb_frame(*game.last)).crop((0, 0, 240, 112))


def _run(game, generic, encoded, *, species=SPECIES, shiny=False, snapshots=None, soft=False):
    _init(game, encoded, species, shiny)
    original = generic if species == SPECIES else dict(zip(DISPLAY_NAMES, terastal_assets(), strict=True))
    original_back, original_palette = _palette(game, original, shiny=shiny)
    before_foe = visible_battle_sprites(game, generic)['front']
    if snapshots is not None and not snapshots:
        snapshots.append(_field_image(game))

    open_move_menu(game)
    pulse(game, SELECT, wait=28)
    assert modes(game) == SELECT_TERA
    pulse(game, A, wait=28)
    await_frames(game, lambda: tera_state(game) == bytes((1, encoded)), 2100, 'mask activation', advance=True)
    _settle(game)
    active = original if species == SPECIES else dict(zip(DISPLAY_NAMES, stellar_art.assets(), strict=True))
    transformed, tinted = _palette(game, active, encoded, shiny, soft=soft)
    if snapshots is not None:
        snapshots.append(_field_image(game))
    assert tinted != original_palette and transformed['obj_palette_slot'] == original_back['obj_palette_slot']
    hues = {tinted}
    for _ in range(4):
        game.run(16)
        _, phase_palette = _palette(game, active, encoded, shiny, soft=soft)
        hues.add(phase_palette)
    assert len(hues) >= 2
    expected_foe = visible_battle_sprites(game, generic)['front']
    assert expected_foe['obj_palette_slot'] == before_foe['obj_palette_slot']

    run_switch(game, 1)
    game.run(12)
    untransformed, _ = _palette(game, generic)
    assert untransformed['obj_palette_slot'] == transformed['obj_palette_slot']
    assert visible_battle_sprites(game, generic)['front']['palette'] == 'normal'
    assert tera_state(game) == bytes((1, encoded))
    run_switch(game, 0)
    after, reentered_palette = _palette(game, active, encoded, shiny, soft=soft)
    assert reentered_palette in hues and after['obj_palette_slot'] == transformed['obj_palette_slot']
    return {'species': species, 'shiny': shiny, 'encoded_type': encoded,
            'shader_phases': len(hues), 'stock_unrelated_front': True,
            'switch_out_cleared': True, 'switch_in_restored': True,
            'before_palette_sha256': original_palette, 'shader_palette_sha256': tinted,
            'battle_tiles_match_native_pictures': True}


def _double_slots(game):
    oam = read_display(game, 0x07000000)
    slots = {attr2 >> 12 for attr0, attr1, attr2, _ in struct.iter_unpack('<4H', oam)
             if not attr0 & 0xE200 and attr1 >> 14 == 3 and (attr0 & 255) < 112}
    assert {0, 1, 2, 3} <= slots
    return read_display(game, 0x05000000)[0x200:0x280]


def _doubles(game, *, soft=False):
    begin_battle(game, STATE.read_bytes(), double=True, ally_move=SPLASH)
    seed_ram(game, PARTY + PARTY_MON_SIZE + BOX_FIELD, bytes((TAG + REGULAR,)))
    for address in battle_mons(game):
        seed_ram(game, address + 12, struct.pack('<4H', *([SPLASH] * 4)))
        seed_ram(game, address + 0x24, bytes([40] * 4))
    stock = _double_slots(game)

    open_move_menu(game)
    pulse(game, A, wait=20)
    if game.word(PLAYER_CONTROLLER) == CHOOSE_TARGET:
        pulse(game, A, wait=20)
    second_controller = PLAYER_CONTROLLER + 8
    pulse(game, A, wait=28)
    assert game.word(second_controller) == CHOOSE_MOVE
    pulse(game, SELECT, wait=28)
    second_mode = (game.read(game.word(GIMMICKS), 1)[0] >> 3) & 7
    assert second_mode == SELECT_TERA
    pulse(game, A, wait=28)
    await_frames(game, lambda: tera_state(game) == bytes((2, REGULAR)), 1900, 'second battler crystal activation',
                 advance=True)
    _settle(game)
    for _ in range(32):
        frame = game.read(mask.FRAME, 1)[0]
        if 3 <= (frame & 15) < 14:
            active = _double_slots(game)
            assert active[:64] == stock[:64] and active[96:] == stock[96:]
            projected = mask.palette_mask(stock[64:96], REGULAR, frame, soft=soft)
            assert active[64:96] == projected and projected != stock[64:96]
            return {'transformed_battler': 2, 'unchanged_battlers': [0, 1, 3]}
        game.run(1)
    raise AssertionError('No settled crystal palette in a double battle')


def verify(image, digest, *, screenshot=None, soft=False):
    assert sha256(image.read_bytes()).hexdigest() == digest
    generic = gen9_assets.load_assets(SPECIES_SYMBOL)['assets']
    snapshots = [] if screenshot is not None else None
    with TemporaryDirectory(prefix='next92-crystal-mask-') as folder:
        game = Session(image, Path(folder))
        try:
            regular = _run(game, generic, REGULAR, snapshots=snapshots, soft=soft)
            brilliant = _run(game, generic, mask.STELLAR, snapshots=snapshots, soft=soft)
            shiny = _run(game, generic, REGULAR, shiny=True, soft=soft)
            terapagos = _run(game, generic, mask.STELLAR, species=TERAPAGOS, soft=soft)
            doubles = _doubles(game, soft=soft)
        finally:
            game.close()
    assert regular['shader_palette_sha256'] != brilliant['shader_palette_sha256']
    if screenshot is not None:
        from PIL import Image

        assert len(snapshots) == 3
        comparison = Image.new('RGB', (3 * 240, 112))
        for index, panel in enumerate(snapshots):
            comparison.paste(panel, (index * 240, 0))
        comparison.save(screenshot)
    return {'status': 'pass', 'rom_sha256': digest, 'ordinary': regular,
            'stellar': brilliant, 'shiny': shiny, 'terapagos': terapagos, 'doubles': doubles}
