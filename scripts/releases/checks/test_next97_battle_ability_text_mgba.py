"""Verify the complete ability descriptions rendered in the live Mega summary."""

from hashlib import sha256

from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from test_ability_summary_text_mgba import (
    ability_name, capture, pointer, verify_terminal_glyphs,
)
from test_next87_mega_abilities import _battle_summary
from test_next97_mega_abilities_mgba import (
    HEATRAN, HEATRANITE, POSE_TAGS, PREMIUM_GRADE, SPLASH, WATER_COMPACTION,
    WATER_GUN, Session, play_turn, poses, start_heatran, start_tatsugiri,
)
from test_ogerpon_summary_profile_mgba import section


def verify(image, digest, screenshots):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    expected = {
        WATER_COMPACTION: (HEATRAN, '遇水凝固', ['受到水属性招式攻击时，', '物防会大幅提高。']),
        PREMIUM_GRADE: (poses.SPECIES, '特上', ['出场时，', '特攻提高一级。']),
    }
    # Use the same native renderer with a known target ability as a pixel reference.
    reference = bytearray(payload)
    samples = {ability: row[0] for ability, row in expected.items()}
    table = pointer(payload, 0x1D73A50)
    for ability, species in samples.items():
        struct.pack_into('<3H', reference, table + 6*species, *([ability]*3))
    reference = bytes(reference)
    screens = capture(reference, samples, verify_ability=True, species_by_ability=samples)
    glyphs = verify_terminal_glyphs(reference, samples)
    panels = {ability: tuple(sha256(section(screen, a, b)).hexdigest()
                             for a, b in ((75, 88), (90, 119)))
              for ability, screen in screens.items()}
    assert {ability: [row['text'] for row in text] for ability, text in glyphs.items()} == {
        ability: row[2] for ability, row in expected.items()}
    assert {ability: ability_name(payload, ability) for ability in samples} == {
        ability: row[1] for ability, row in expected.items()}

    screenshots.mkdir(parents=True, exist_ok=True)
    cases = []
    with TemporaryDirectory(prefix='next97-battle-text-') as directory:
        folder = Path(directory)
        isolated = folder / image.name
        isolated.write_bytes(payload)
        game = Session(isolated, folder)
        try:
            start_heatran(game, HEATRAN, HEATRANITE, 35, 0, SPLASH, 15, WATER_GUN)
            after = play_turn(game, mega=True, foe_move=WATER_GUN)
            assert after['ability'] == WATER_COMPACTION
            assert _battle_summary(game) == panels[WATER_COMPACTION]
            screenshot = screenshots / 'heatran-summary.png'
            game.screenshot(screenshot)
            cases.append({'form': 'heatran-mega', 'ability': WATER_COMPACTION, 'screenshot': screenshot.name})
            for pose, tag in zip(poses.POSES, POSE_TAGS, strict=True):
                start_tatsugiri(game, tag)
                after = play_turn(game, mega=True)
                assert after['ability'] == PREMIUM_GRADE
                assert _battle_summary(game) == panels[PREMIUM_GRADE]
                screenshot = screenshots / f'tatsugiri-{pose}-summary.png'
                game.screenshot(screenshot)
                cases.append({'form': f'tatsugiri-mega-{pose}', 'ability': PREMIUM_GRADE,
                              'screenshot': screenshot.name})
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'battle_summary_cases': cases, 'description_terminal_glyphs': glyphs}
