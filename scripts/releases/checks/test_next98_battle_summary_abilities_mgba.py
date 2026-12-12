"""Verify party summary abilities for active, benched, and restored battle forms."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_mega_tatsugiri as tatsugiri
from gba_tool import native_ogerpon_masks as masks, native_tera_shift as shift
from gba_tool import native_terastal_species as tera, native_zero_to_hero as hero
from gba_tool.native_ogerpon_mask_summary import SUMMARY, SUMMARY_SLOT
from gba_tool.native_terapagos_art import BATTLE_FLAG
from gba_tool.native_terastal_items import BOX_FIELD, TAG
from test_ability_summary_text_mgba import ability_name, capture, pointer, verify_terminal_glyphs
from test_native_mega_feraligatr_mgba import PARTY, choosing, pulse, snapshot
from test_next36_mega_mgba import (
    CONFIRM, KEY_STONE, OPPONENT, STATE, TOGGLE_MEGA, await_frames, gift, open_move_menu,
)
from test_next37_ability_update_mgba import Session, write
from test_next87_mega_abilities import _battle_summary
from test_next90_terastal_selection_mgba import modes, tera_state
from test_next97_mega_abilities_mgba import (
    HEATRAN, HEATRANITE, POSE_TAGS, PREMIUM_GRADE, SPLASH, WATER_COMPACTION, poses,
)
from test_ogerpon_mask_summary_mgba import A, DOWN, key, open_summary
from test_ogerpon_summary_profile_mgba import rendered, section
from test_palafin_hero_art_mgba import start as start_palafin
from test_zero_to_hero_mgba import RIGHT, run_switch

HEATRAN_BASE, TATSUGIRI_BASE, SAND_VEIL = 18, 354, 8
STONE_MASK, MASK_ABILITY = 845, 5
GARCHOMP, GARCHOMPITE, SAND_FORCE = 498, 347, 159
SAMPLES = {
    HEATRAN_BASE: 1, WATER_COMPACTION: 4, TATSUGIRI_BASE: 7, PREMIUM_GRADE: 10,
    hero.ABILITY: 13, SAND_VEIL: 16, shift.SHIFT: 19, shift.SHELL: 21,
    tera.TERAFORM_ZERO: 23, MASK_ABILITY: 25, tera.EMBODY_ASPECT: 27, SAND_FORCE: 29,
}


def start_pair(game, species, *, held=0, mega=False, assigned=0, tag=0):
    game.restore(STATE.read_bytes())
    game.frame = 0
    game.run(3)
    for slot in (0, 1):
        gift(game, species, 10, held)
        record = bytearray(game.read(PARTY + slot*100, 100))
        if tag:
            struct.pack_into('<H', record, poses.STORAGE, tag)
        struct.pack_into('<4H4B', record, 44, *([SPLASH] * 4), *([30] * 4))
        struct.pack_into('<H', record, 28, sum(struct.unpack_from('<24H', record, 32)) & 0xFFFF)
        write(game, PARTY + slot*100, bytes(record))
    if assigned:
        write(game, PARTY + BOX_FIELD, bytes((TAG + assigned,)))
    if mega:
        game.inject_script(b'\x44' + struct.pack('<HH', KEY_STONE, 1) + b'\x02')
        game.run(25)
    game.inject_script(b'\xb6' + struct.pack('<HBH', OPPONENT, 2, 0) + b'\xb7\x02')
    game.run(330)
    await_frames(game, lambda: choosing(game), 3000, 'summary fixture battle', advance=True)
    game.run(40)


def transform(game, ability, *, assigned=0):
    open_move_menu(game)
    pulse(game, TOGGLE_MEGA)
    assert modes(game) == (5 if assigned else 4), snapshot(game)
    pulse(game, CONFIRM, 1)
    await_frames(game, lambda: choosing(game), 6500, 'transformed action menu', advance=True)
    game.run(40)
    assert snapshot(game)['ability'] == ability
    if assigned:
        assert tera_state(game) == bytes((1, assigned))


def current_panel(game):
    panel = rendered(game)
    return (panel['name'], panel['description'])


def pair(game, expected, *, screenshot=None):
    checkpoint = game.state()
    first = _battle_summary(game)
    address = game.word(SUMMARY) + SUMMARY_SLOT
    assert game.read(address, 1) == b'\0'
    key(game, DOWN)
    assert game.read(address, 1) == b'\1'
    second = current_panel(game)
    if screenshot:
        game.screenshot(screenshot)
    game.restore(checkpoint)
    return {'expected': expected, 'panels': (first, second),
            **({'screenshot': screenshot.name} if screenshot else {})}


def after_battle(game, ability):
    game.run(40)
    for button in (DOWN, RIGHT, A):
        key(game, button)
    await_frames(game, lambda: not game.read(BATTLE_FLAG, 1)[0] & 2,
                 3200, 'return to field from summary fixture', advance=True)
    game.run(45)
    open_summary(game)
    return {'expected': (ability,), 'panels': (current_panel(game),)}


def cycle(game, ordinary, changed, *, screenshot=None, backup=None, restored=None):
    if backup is None:
        backup = ordinary
    active = pair(game, (changed, backup))
    assert run_switch(game, 1)['party_slot'] == 1
    game.run(35)
    assert snapshot(game)['ability'] == backup
    benched = pair(game, (backup, changed), screenshot=screenshot)
    assert run_switch(game, 0)['party_slot'] == 0
    game.run(35)
    assert snapshot(game)['ability'] == changed
    returned = pair(game, (changed, backup))
    field = after_battle(game, ordinary if restored is None else restored)
    return {'active': active, 'benched': benched, 'returned': returned, 'after_battle': field}


def captures(game, screenshot_dir):
    checks = {}

    def path(label):
        return screenshot_dir / f'{label}-benched.png' if screenshot_dir else None

    for label, species, stone, tag, ordinary, changed in (
        ('garchomp-stock-mega', GARCHOMP, GARCHOMPITE, 0, SAND_VEIL, SAND_FORCE),
        ('heatran-mega', HEATRAN, HEATRANITE, 0, HEATRAN_BASE, WATER_COMPACTION),
        *((f'tatsugiri-mega-{pose}', poses.SPECIES, tatsugiri.STONE, tag, TATSUGIRI_BASE, PREMIUM_GRADE)
          for pose, tag in zip(poses.POSES, POSE_TAGS, strict=True)),
    ):
        start_pair(game, species, held=stone, mega=True, tag=tag)
        transform(game, changed)
        checks[label] = cycle(game, ordinary, changed, screenshot=path(label))

    start_palafin(game)
    assert run_switch(game, 1)['hero_mask'] == 1
    assert run_switch(game, 0)['hero_mask'] == 1
    game.run(35)
    checks['palafin-hero'] = cycle(game, hero.ABILITY, hero.ABILITY, backup=SAND_VEIL,
                                    screenshot=path('palafin-hero'))

    start_pair(game, shift.SPECIES, assigned=tera.STELLAR)
    never_sent = pair(game, (shift.SHELL, shift.SHIFT))
    assert run_switch(game, 1)['party_slot'] == 1
    game.run(35)
    ordinary_terastal = pair(game, (shift.SHELL, shift.SHELL), screenshot=path('terapagos-terastal'))
    assert run_switch(game, 0)['party_slot'] == 0
    game.run(35)
    transform(game, tera.TERAFORM_ZERO, assigned=tera.STELLAR)
    checks['terapagos-stellar'] = {'never_sent_control': never_sent, 'prior_terastal': ordinary_terastal,
                                   **cycle(game, shift.SHELL, tera.TERAFORM_ZERO, restored=shift.SHIFT,
                                           screenshot=path('terapagos-stellar'))}

    assigned, _ = tera.MASK_TYPES[STONE_MASK]
    start_pair(game, masks.SPECIES, held=STONE_MASK, assigned=assigned)
    transform(game, tera.EMBODY_ASPECT, assigned=assigned)
    checks['ogerpon-terastal'] = cycle(game, MASK_ABILITY, tera.EMBODY_ASPECT,
                                      screenshot=path('ogerpon-terastal'))
    return checks


def verify(image: Path, digest: str, screenshots: Path | None = None):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    reference = bytearray(payload)
    table = pointer(payload, 0x1D73A50)
    for ability, species in SAMPLES.items():
        struct.pack_into('<3H', reference, table + 6*species, ability, ability, ability)
    screens = capture(bytes(reference), SAMPLES, verify_ability=True, species_by_ability=SAMPLES)
    panels = {ability: tuple(sha256(section(screen, start, end)).hexdigest()
                             for start, end in ((75, 88), (90, 119)))
              for ability, screen in screens.items()}
    with TemporaryDirectory(prefix='next98-summary-abilities-') as temporary:
        directory = Path(temporary)
        isolated = directory / 'isolated.gba'
        isolated.write_bytes(payload)
        game = Session(isolated, directory)
        try:
            cases = captures(game, screenshots)
        finally:
            game.close()
    matched = {panel: ability for ability, panel in panels.items()}
    failures = []
    for label, phases in cases.items():
        for phase, result in phases.items():
            expected = result.pop('expected')
            observed = tuple(matched.get(panel) for panel in result['panels'])
            if observed != expected:
                failures.append((label, phase, expected, observed))
            result['ability_ids'] = observed
    assert not failures, failures
    changed = {ability: SAMPLES[ability] for ability in (
        WATER_COMPACTION, PREMIUM_GRADE, shift.SHELL, tera.TERAFORM_ZERO, tera.EMBODY_ASPECT)}
    glyphs = verify_terminal_glyphs(bytes(reference), changed)
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro', 'cases': cases,
            'ability_names': {ability: ability_name(payload, ability) for ability in SAMPLES},
            'terminal_glyphs': glyphs, 'user_save_used': False}
