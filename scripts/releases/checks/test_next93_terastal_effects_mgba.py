"""Check crystal particles, visible battlers and continued move execution in mGBA."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_terastal_effects as particles, native_terastal_selection as selection
from gba_tool.native_bisharp_evolution import HIT_MARKER
from gba_tool.reference_data import UE55_TYPES
from gba_tool.rom import GBA_BASE
from research_ue56_warp import Session
from test_milk_drink_mgba import seed_ram
from test_next38_dudunsparce_art_mgba import read_display
from test_next90_terastal_selection_mgba import A, SELECT, STATE, battle, halfword, modes, pulse, tera_state
from test_next91_terastal_effects_mgba import CURSOR, TARGET_HP, _field


def _own_battler(game):
    control, = struct.unpack_from('<H', read_display(game, 0x04000000))
    assert control & 0x1000
    oam = read_display(game, 0x07000000)
    positions = [(a & 255, b & 511) for a, b, c, _ in struct.iter_unpack('<4H', oam)
                 if a & 0x0300 != 0x0200 and not a & 0xC000 and b >> 14 == 3
                 and a & 255 < 112 and b & 511 < 120 and c >> 12 == 0]
    assert len(positions) == 1, positions
    return positions[0]


def _colored_particles(game, facets):
    palettes = read_display(game, 0x05000000)[0x200:]
    oam = read_display(game, 0x07000000)
    for a, b, c, _ in struct.iter_unpack('<4H', oam):
        slot = c >> 12
        if a & 0x0300 != 0x0200 and a & 255 < 112 and b & 511 < 120 and slot >= 4:
            start = slot * 32 + 18
            if palettes[start:start + 6] == facets:
                return True
    return False


def _scene(game, fixture, encoded, script, *, effects=True):
    battle(game, fixture, 25, 0, encoded, 0)
    if not effects:
        seed_ram(game, HIT_MARKER, struct.pack('<I', game.word(HIT_MARKER) | 0x80))
    position = _own_battler(game)
    target_hp = halfword(game, TARGET_HP)
    pulse(game, SELECT)
    assert modes(game) == selection.SELECT_TERA
    game.run(1, (A,))
    frames = changed = colored = 0
    facets = particles._FACETS.get(encoded)
    first = peak = None
    waiting = script + 17
    for frame in range(1200):
        if game.word(CURSOR) == waiting:
            assert _own_battler(game) == position, (encoded, frames)
            frames += 1
            if effects and facets:
                colored += _colored_particles(game, facets)
            current = _field(game)
            if first is None:
                first = current
            delta = sum(first[i:i + 3] != current[i:i + 3] for i in range(0, len(current), 3))
            if delta > changed:
                changed, peak = delta, current
        if halfword(game, TARGET_HP) < target_hp:
            break
        game.run(1, (A,) if frame % 90 < 4 else ())
    else:
        raise AssertionError(f'The selected attack did not finish after crystal type {encoded}')
    if effects:
        assert 20 <= frames < 100 and 40 <= changed < 3600 and peak, (encoded, frames, changed)
        if facets:
            assert colored >= 10, (encoded, colored)
    else:
        assert frames == 1 and changed == 0, (frames, changed)
    assert tera_state(game) == bytes((1, encoded))
    return {'effect_frames': frames, 'visible_battler_frames': frames, 'peak_changed_field_pixels': changed,
            'peak_frame_sha256': sha256(peak or first).hexdigest(), 'attack_completed': True,
            'type_colored_particle_frames': colored}, peak


def verify(image, digest, *, screenshot=None):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    variants = tuple(selection._effect_script(message, *effect)
                     for message, effect in zip(selection.PRINT_IDS, selection.NEXT93_EFFECTS, strict=True))
    offset = payload.index(b''.join(variants))
    assert payload.find(b''.join(variants), offset + 1) == -1
    stellar_at = offset + len(variants[0])
    with TemporaryDirectory(prefix='next93-crystal-effect-') as folder:
        game = Session(image, Path(folder))
        try:
            fixture = STATE.read_bytes()
            typed = {name.lower(): _scene(game, fixture, UE55_TYPES[name] + 1, GBA_BASE + offset)
                     for name in ('FIRE', 'WATER', 'GRASS', 'FAIRY')}
            ordinary, ordinary_peak = typed['fire']
            stellar, stellar_peak = _scene(game, fixture, selection.STELLAR, GBA_BASE + stellar_at)
            effects_off, _ = _scene(game, fixture, 11, GBA_BASE + offset, effects=False)
        finally:
            game.close()
    assert ordinary_peak != stellar_peak and stellar['effect_frames'] > ordinary['effect_frames'] + 20
    assert len({frame for _, frame in typed.values()}) == len(typed)
    if screenshot is not None:
        from PIL import Image

        comparison = Image.new('RGB', (480, 236))
        panels = (ordinary_peak, typed['water'][1], typed['grass'][1], stellar_peak)
        for index, frame in enumerate(panels):
            comparison.paste(Image.frombytes('RGB', (240, 118), frame), (240 * (index % 2), 118 * (index // 2)))
        comparison.save(screenshot)
    return {'rom_sha256': digest, 'status': 'pass', 'ordinary': ordinary, 'stellar': stellar,
            'ordinary_colors': {name: proof for name, (proof, _) in typed.items()},
            'effects_disabled': effects_off, 'emulator': 'mGBA'}
