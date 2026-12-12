"""Confirm the two native crystal effects render and return to the chosen move."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool import native_terastal_selection as selection
from gba_tool.rom import GBA_BASE
from research_ue56_warp import Session, rgb_frame
from test_next90_terastal_selection_mgba import A, MONS, SELECT, STATE, battle, halfword, modes, pulse, tera_state

CURSOR, TARGET_HP = 0x02024214, MONS + 88 + 0x28


def _field(game):
    image, width, height, pitch, fmt = game.last
    return rgb_frame(image, width, height, pitch, fmt)[:width * 118 * 3]


def _scene(game, fixture, encoded, script):
    battle(game, fixture, 25, 0, encoded, 0)
    target_hp = halfword(game, TARGET_HP)
    pulse(game, SELECT)
    assert modes(game) == selection.SELECT_TERA
    before = _field(game)
    game.run(1, (A,))
    waiting = script + 17  # Native waitstate after playanimation.
    frames = changed = 0
    peak = b''
    for frame in range(1500):
        if game.word(CURSOR) == waiting:
            frames += 1
            if frames % 3 == 0:
                current = _field(game)
                delta = sum(before[i:i + 3] != current[i:i + 3] for i in range(0, len(current), 3))
                if delta > changed:
                    changed, peak = delta, current
        if halfword(game, TARGET_HP) < target_hp:
            break
        game.run(1, (A,) if frame % 90 < 4 else ())
    else:
        raise AssertionError(f'The selected attack did not finish after crystal type {encoded}')
    assert frames >= 10 and changed >= 100 and tera_state(game) == bytes((1, encoded)), (encoded, frames, changed)
    return {'effect_frames': frames, 'peak_changed_field_pixels': changed,
            'peak_frame_sha256': sha256(peak).hexdigest(), 'attack_completed': True}


def verify(image, digest):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    variants = tuple(selection._effect_script(message, *effect)
                     for message, effect in zip(selection.PRINT_IDS, selection.EFFECTS))
    offset = payload.index(b''.join(variants))
    assert payload.find(b''.join(variants), offset + 1) == -1
    stellar_at = offset + len(variants[0])
    with TemporaryDirectory(prefix='next91-crystal-effect-') as folder:
        game = Session(image, Path(folder))
        try:
            fixture = STATE.read_bytes()
            ordinary = _scene(game, fixture, 11, GBA_BASE + offset)
            stellar = _scene(game, fixture, selection.STELLAR, GBA_BASE + stellar_at)
        finally:
            game.close()
    assert ordinary['peak_frame_sha256'] != stellar['peak_frame_sha256']
    assert stellar['effect_frames'] - ordinary['effect_frames'] >= 20
    return {'rom_sha256': digest, 'status': 'pass', 'ordinary': ordinary, 'stellar': stellar, 'emulator': 'mGBA'}
