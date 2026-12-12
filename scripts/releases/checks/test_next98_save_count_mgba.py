"""Check the actual Pokédex count on the in-game Save and Trainer cards."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import research_ue56_save_stream as native
from research_ue56_warp import Session
from test_item_icons_ui_mgba import MAIN_CALLBACK
from test_next37_dex_text_mgba import frame
from test_next42_kubfu_mgba import CONFIRM, SOUTH, START, boot_flash
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes
from test_next96_save_dex_count_mgba import _flash_with_count

SAVE_FIELD = 0x08085E5D
TRAINER_SCREEN = 0x080C2711
SAVE_CROP, TRAINER_CROP = (91, 57, 121, 73), (112, 75, 145, 91)
DISPLAY = {
    0: ('499c3bc8927066b7289b1eb1deb097c49dd003c3db7896dae79d91a976deb13f',
        '1bdfd1b1b75c624eca632c83413a9a2906b21f79b081f10caa3bc81d43c5511f'),
    999: ('0c74980bcaae87de768a08edbc80b246eda4bd36ca48267c73a28ff0d5cd1e65',
          'aa0d38abe674311555912feaf7039e937c803c4172208ccba575f45e1ff753a6'),
    1000: ('e3672fe52c783d72e3a44eaf8335020d15b1f991739295d83e0ddafc80cc2cd6',
           '3cc9a075a30c903fc9a2232a32dd35674c5df44b19400e5bae38458e7db7d6ba'),
    1025: ('b5a1141018fd94d84eda0499d61525d54b5467f0bdc85bb89ca95fb35a4e6c83',
           '9ff4e8138a2bbeb6a9e74bbeb9cc9315e85d91e3b1f92aa34d80e1a174af5eb3'),
}


def _screens(game, flash):
    boot_flash(game, flash)
    game.run(12, (START,))
    game.run(180)
    for _ in range(3):
        game.run(8, (SOUTH,))
        game.run(20)
    menu = game.state()

    game.run(12, (CONFIRM,))
    game.run(200)
    assert game.word(MAIN_CALLBACK) == TRAINER_SCREEN
    trainer = frame(game)
    assert flash_bytes(game) == flash

    game.restore(menu)
    game.run(8, (SOUTH,))
    game.run(20)
    game.run(12, (CONFIRM,))
    game.run(200)
    assert game.word(MAIN_CALLBACK) == SAVE_FIELD and flash_bytes(game) == flash
    return frame(game), trainer


def verify(image, digest, save_path, *, screenshots=None):
    payload, source = image.read_bytes(), save_path.read_bytes()
    assert sha256(payload).hexdigest() == digest and len(source) == FLASH_SIZE + 16
    previous_rom, native.ROM = native.ROM, payload
    try:
        fixtures = {count: _flash_with_count(source, count) for count in DISPLAY}
    finally:
        native.ROM = previous_rom
    cases = []
    with TemporaryDirectory(prefix='next98-save-card-count-') as directory:
        for count, flash in fixtures.items():
            game = Session(image, Path(directory))
            try:
                save, trainer = _screens(game, flash)
                save_hash = sha256(save.crop(SAVE_CROP).tobytes()).hexdigest()
                trainer_hash = sha256(trainer.crop(TRAINER_CROP).tobytes()).hexdigest()
                assert (save_hash, trainer_hash) == DISPLAY[count], (count, save_hash, trainer_hash)
                cases.append({'count': count, 'save_crop_sha256': save_hash,
                              'trainer_crop_sha256': trainer_hash})
                if screenshots is not None and count in (999, 1000, 1025):
                    screenshots.mkdir(parents=True, exist_ok=True)
                    save.save(screenshots / f'save-card-{count}.png')
                    trainer.save(screenshots / f'trainer-card-{count}.png')
            finally:
                game.close()
    assert save_path.read_bytes() == source
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'save_sha256': sha256(source).hexdigest(), 'cases': cases, 'flash_unchanged': True}
