"""Verify native Mega battle ability names and stat messages in mGBA."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from research_ue56_warp import Session, rgb_frame
from test_next97_mega_abilities_mgba import (
    CONFIRM, HEATRAN, HEATRANITE, POSE_TAGS, PREMIUM_GRADE, RECORDED_ABILITY, SPLASH,
    TOGGLE_MEGA, WATER_COMPACTION, WATER_GUN, enemy_move, halfword, open_move_menu,
    pulse, start_heatran, start_tatsugiri,
)

from gba_tool.adapters import encode_text

DISPLAYED = 0x02022E2C
CASES = (
    ('heatran', WATER_COMPACTION, '席多蓝恩的遇水凝固!', '席多蓝恩的防御\n急剧提升！'),
    ('tatsugiri', PREMIUM_GRADE, '米立龙发动特性特上!', '米立龙的特攻\n提升！'),
)


def screenshot(game, path, text):
    screen = rgb_frame(*game.last)
    lines = []
    for y0 in (121, 137)[:text.count('\n') + 1]:
        points = []
        for y in range(y0, y0 + 13):
            for x in range(13, 230):
                start = (240 * y + x) * 3
                if min(screen[start:start+3]) >= 232:
                    points.append((x, y))
        assert points, (text, y0)
        xs, ys = zip(*points)
        bounds = [min(xs), min(ys), max(xs), max(ys)]
        assert bounds[2] < 224 and bounds[3] < 152, (text, bounds)
        lines.append(bounds)
    game.screenshot(path)
    return {'text': text, 'frame': game.frame, 'text_pixel_bounds': lines, 'screenshot': path.name}


def battle(game, directory, label, ability, activation, effect):
    if ability == WATER_COMPACTION:
        start_heatran(game, HEATRAN, HEATRANITE, 35, 0, SPLASH, 15, WATER_GUN)
        enemy_move(game, WATER_GUN)
    else:
        start_tatsugiri(game, POSE_TAGS[0])
    open_move_menu(game)
    pulse(game, TOGGLE_MEGA)
    pulse(game, CONFIRM, 1)

    results = {}
    pending = {'activation': activation, 'effect': effect}
    first_seen = {}
    for frame in range(3500):
        for phase, message in pending.items():
            encoded = encode_text(message)
            if phase in results or game.read(DISPLAYED, len(encoded)) != encoded:
                continue
            first_seen.setdefault(phase, frame)
            if frame - first_seen[phase] >= 58:
                assert halfword(game, RECORDED_ABILITY) == ability
                results[phase] = screenshot(game, directory/f'{label}-{phase}.png', message)
        if len(results) == len(pending):
            return {'ability': ability, **results}
        game.run(1, (CONFIRM,) if frame % 90 < 4 else ())
    raise AssertionError((label, first_seen, tuple(results)))


def verify(image: Path, digest: str, screenshots: Path):
    data = image.read_bytes()
    assert sha256(data).hexdigest() == digest
    with TemporaryDirectory(prefix='next97-ability-display-') as temporary:
        directory = Path(temporary)
        rom = directory / 'isolated.gba'
        rom.write_bytes(data)
        game = Session(rom, directory)
        try:
            cases = {case[0]: battle(game, screenshots, *case) for case in CASES}
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA libretro', 'cases': cases}
