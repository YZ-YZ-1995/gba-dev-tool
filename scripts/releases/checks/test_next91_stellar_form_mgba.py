"""Verify Stellar Terapagos's exact active OBJ art and ability in native battles."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_tera_shift as shift, native_terapagos_art as terastal
from gba_tool import native_terapagos_stellar_art as stellar, native_terastal_species as species
from gba_tool.native_ogerpon_mask_summary import SUMMARY, SUMMARY_SLOT
from gba_tool.battle_party_tail import BATTLE_POINTER
from gba_tool.native_terastal_items import BOX_FIELD, TAG
from research_ue56_warp import Session
from test_ability_summary_text_mgba import capture, pointer, verify_terminal_glyphs
from test_mega_profile_art_mgba import ordinary_assets
from test_milk_drink_mgba import A, SPLASH, seed_ram
from test_next36_mega_mgba import await_frames, gift, open_move_menu
from test_next42_kubfu_mgba import NORTH
from test_next90_terastal_selection_mgba import SELECT, modes, tera_state
from test_next38_dudunsparce_art_mgba import MONS, PARTY, STATE, choosing, halfword
from test_next87_mega_abilities import _battle_summary
from test_ogerpon_mask_art_mgba import DISPLAY_NAMES, ENEMY_PARTY, set_shiny, visible
from test_ogerpon_mask_summary_mgba import DOWN, key, visible as summary_picture
from test_ogerpon_summary_profile_mgba import section
from test_zero_to_hero_mgba import pulse, run_switch


def _summary_slot(game, slot, assets, shiny):
    address = game.word(SUMMARY) + SUMMARY_SLOT
    if game.read(address, 1)[0] != slot:
        key(game, DOWN if slot else NORTH)
    assert game.read(address, 1)[0] == slot
    return summary_picture(game, assets, shiny)


def case(game, shiny, ability_panel, *, summary_art=False):
    game.restore(STATE.read_bytes())
    game.run(3)
    gift(game, shift.SPECIES, 10)
    gift(game, shift.SPECIES if summary_art else 27, 10)
    game.inject_script(b'\x7B' + struct.pack('<BBH', 0, 0, SPLASH) + b'\x02')
    game.run(25)
    game.inject_script(b'\xB6' + struct.pack('<HBH', shift.SPECIES, 6, 0) + b'\x02')
    game.run(25)
    if shiny:
        set_shiny(game, PARTY, 0, species=shift.SPECIES)
        set_shiny(game, ENEMY_PARTY, 0, species=shift.SPECIES)
    seed_ram(game, PARTY + BOX_FIELD, bytes((TAG + species.STELLAR,)))
    game.inject_script(b'\xB7\x02')
    await_frames(game, lambda: choosing(game), 3200, 'Terapagos action menu', advance=True)
    game.run(45)
    palette = 'shiny' if shiny else 'normal'
    old_art = dict(zip(DISPLAY_NAMES, terastal.assets(), strict=True))
    new_art = dict(zip(DISPLAY_NAMES, stellar.assets(), strict=True))
    old = visible(game, old_art, {'front', 'back'})
    assert {match['palette'] for match in old.values()} == {palette}
    portraits = {}
    if summary_art:
        checkpoint = game.state()
        _battle_summary(game)
        portraits['terastal'] = _summary_slot(game, 0, tuple(old_art.values()), shiny)
        portraits['untransformed_second_slot'] = _summary_slot(
            game, 1, ordinary_assets(game.payload, shift.SPECIES), False)
        game.restore(checkpoint)
    assert halfword(game, shift.ABILITIES) == shift.SHELL
    old_max_hp = halfword(game, MONS + 0x2C)
    foe = MONS + 88
    seed_ram(game, foe + 12, struct.pack('<4H', *([SPLASH] * 4)))
    seed_ram(game, foe + 0x24, bytes([40] * 4))
    seed_ram(game, species.WEATHER, b'\x01\0')
    terrain = game.word(BATTLE_POINTER) + 0xD4
    seed_ram(game, terrain, struct.pack('<I', game.word(terrain) | 0x200))

    open_move_menu(game)
    pulse(game, SELECT, wait=28)
    assert modes(game) == 5
    pulse(game, A, wait=28)
    await_frames(game, lambda: tera_state(game) == bytes((1, species.STELLAR)), 2100, 'Stellar activation', advance=True)
    assert halfword(game, shift.ABILITIES) == species.TERAFORM_ZERO
    assert halfword(game, MONS + 0x2C) > old_max_hp
    assert halfword(game, species.WEATHER) == 0 and not game.word(terrain) & species.TERRAIN_MASK
    await_frames(game, lambda: choosing(game), 3800, 'action menu after Stellar activation', advance=True)
    game.run(25)
    checkpoint = game.state()
    assert _battle_summary(game) == ability_panel
    if summary_art:
        portraits['stellar'] = _summary_slot(game, 0, tuple(new_art.values()), shiny)
    game.restore(checkpoint)
    if not summary_art:
        active = visible(game, new_art, {'back'})['back']
        assert active['palette'] == palette
        assert visible(game, old_art, {'front'})['front']['palette'] == palette

    run_switch(game, 1)
    if summary_art:
        checkpoint = game.state()
        assert halfword(game, shift.ABILITIES) == shift.SHELL
        _battle_summary(game)
        # The native battle party menu moves the newly active member to row zero.
        portraits['active_second_slot'] = _summary_slot(game, 0, tuple(old_art.values()), False)
        portraits['benched_stellar'] = _summary_slot(game, 1, tuple(new_art.values()), shiny)
        game.restore(checkpoint)
    run_switch(game, 0)
    assert halfword(game, shift.ABILITIES) == species.TERAFORM_ZERO
    if summary_art:
        _battle_summary(game)
        portraits['after_switch'] = _summary_slot(game, 0, tuple(new_art.values()), shiny)
        return {'shiny': shiny, 'battle_summary_portraits': portraits,
                'battle_summary_matches_terraform_zero': True}
    returning = visible(game, new_art, {'back'})['back']
    assert returning['palette'] == palette
    return {'shiny': shiny, 'ordinary_terastal_art': old, 'activated_stellar_art': active,
            'reentry_stellar_art': returning, 'active_ability': species.TERAFORM_ZERO,
            'weather_and_terrain_cleared': True, 'battle_summary_matches_terraform_zero': True}


def verify(image, digest, *, summary_art=False):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    ability = species.TERAFORM_ZERO
    template = bytearray(payload)
    at = pointer(payload, 0x1D73A50) + shift.SPECIES * 6
    # Reference the same summary template with the ability available in the field.
    struct.pack_into('<3H', template, at, ability, ability, ability)
    samples = {ability: shift.SPECIES}
    reference = capture(bytes(template), samples, verify_ability=True, species_by_ability=samples)[ability]
    ability_panel = (sha256(section(reference, 75, 88)).hexdigest(),
                     sha256(section(reference, 90, 119)).hexdigest())
    glyphs = verify_terminal_glyphs(bytes(template), samples)[ability]
    with TemporaryDirectory(prefix='next91-stellar-art-') as directory:
        game = Session(image, Path(directory))
        try:
            cases = [case(game, shiny, ability_panel, summary_art=summary_art) for shiny in (False, True)]
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'cases': cases, 'ability_glyphs': glyphs,
            'user_save_used': False}
