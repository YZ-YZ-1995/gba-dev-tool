"""Compare the restored V5.5.1 startup notice to the original in mGBA."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from gba_tool.rom_profiles import VERIFIED_SHA256
from test_next96_save_dex_count_mgba import verify as verify_continue
from verify_startup_notice import (
    ARTIFACTS, INTRO, MAIN, NEW_GAME, SLATE, START, TITLE, Session, mapped_read, pixels,
    prove_slate_resources,
)

ORIGINAL = ARTIFACTS / 'ue56-next98-development' / 'project' / 'base.gba'
FULL_BRIGHTNESS = 'ee780ea041088bee688d30fab547c55598950d9b1bfd7c0f40c1c7f2363ce17e'
NOTICE_MEMORY = {'tiles': (0x06000000, 19200), 'tilemap': (0x06005800, 1920), 'palette': (0x05000000, 32)}


def boot(path, directory, *, original=False, notice_png=None, title_png=None):
    game = Session(path, directory)
    try:
        first_intro = None
        notice_frames = []
        memory = None
        while first_intro is None and game.frame < 450:
            game.run(1)
            callback = game.word(MAIN)
            if callback == INTRO:
                first_intro = game.frame
            if callback == SLATE:
                screen, pixel_size = pixels(game)
                digest = sha256(screen).hexdigest()
                visible = screen != screen[:pixel_size] * (len(screen) // pixel_size)
                notice_frames.append((game.frame, digest, visible))
                if digest == FULL_BRIGHTNESS and memory is None:
                    if original:
                        prove_slate_resources(game)
                    memory = {name: mapped_read(game, address, size)
                              for name, (address, size) in NOTICE_MEMORY.items()}
                    if notice_png is not None:
                        game.screenshot(notice_png)
        assert first_intro is not None and memory is not None, (first_intro, len(notice_frames))
        game.run(72)
        title_and_new_game = []
        for hold, wait, callback in ((20, 300, TITLE), (12, 300, TITLE), (12, 300, NEW_GAME)):
            game.run(hold, (START,))
            game.run(wait)
            assert game.word(MAIN) == callback
            title_and_new_game.append({'frame': game.frame, 'callback': hex(callback),
                                       'video_sha256': sha256(pixels(game)[0]).hexdigest()})
            if len(title_and_new_game) == 2 and title_png is not None:
                game.screenshot(title_png)
        return notice_frames, memory, first_intro, title_and_new_game
    finally:
        game.close()


def verify(image: Path, digest: str, save_path: Path, *, screenshots: Path | None = None):
    data, source, save = image.read_bytes(), ORIGINAL.read_bytes(), save_path.read_bytes()
    assert sha256(data).hexdigest() == digest and sha256(source).hexdigest() == VERIFIED_SHA256
    assert len(data) == len(source) == 0x2000000
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)

    def output(name):
        return screenshots / name if screenshots is not None else None

    with TemporaryDirectory(prefix='next99-startup-notice-') as temporary:
        directory = Path(temporary)
        reference = directory / 'original.gba'
        restored = directory / 'restored.gba'
        reference.write_bytes(source)
        restored.write_bytes(data)
        original_frames, original_memory, original_intro, original_title = boot(
            reference, directory, original=True, notice_png=output('startup-original.png'))
        restored_frames, restored_memory, restored_intro, restored_title = boot(
            restored, directory, notice_png=output('startup-restored.png'), title_png=output('startup-title.png'))
        expected = [(frame, value) for frame, value, visible in original_frames if visible]
        observed = [(frame, value) for frame, value, visible in restored_frames if visible]
        assert len(expected) == 155 and original_intro == 178
        assert [value for _, value in observed] == [value for _, value in expected], (len(expected), len(observed))
        assert restored_memory == original_memory
        assert [row['callback'] for row in restored_title] == [row['callback'] for row in original_title]
        # The first title sample can land on a different phase of the animation.
        assert [row['video_sha256'] for row in restored_title[1:]] == [
            row['video_sha256'] for row in original_title[1:]], (original_title, restored_title)
        isolated_save = restored.with_suffix('.sav')
        isolated_save.write_bytes(save)
        continued = verify_continue(restored, digest, isolated_save,
                                     screenshot=output('startup-continue-1025.png'))
        assert isolated_save.read_bytes() == save
    assert save_path.read_bytes() == save
    fully_visible = [frame for frame, value in observed if value == FULL_BRIGHTNESS]
    return {'status': 'pass', 'rom_sha256': digest, 'original_sha256': VERIFIED_SHA256,
            'emulator': 'mGBA libretro', 'matching_notice_frames': len(observed),
            'exact_slate_timeline': restored_frames == original_frames,
            'original_first_visible_frame': expected[0][0], 'first_visible_frame': observed[0][0],
            'original_first_intro_frame': original_intro, 'first_intro_frame': restored_intro,
            'intro_delay_frames': restored_intro - original_intro,
            'full_brightness_video_sha256': FULL_BRIGHTNESS,
            'fully_visible_frames': [fully_visible[0], fully_visible[-1]],
            'rendered_memory_sha256': {name: sha256(value).hexdigest() for name, value in restored_memory.items()},
            'title_and_new_game': restored_title,
            'original_title_and_new_game': original_title, 'continue_save': continued, 'user_save_used': False,
            'gba_hardware_verified': False}
