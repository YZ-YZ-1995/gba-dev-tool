"""Compare rendered Pokédex numbers and names on a cold-loaded full save."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from research_ue56_warp import Session
from test_next37_dex_text_mgba import DEX_VIEW, frame
from test_next42_kubfu_mgba import CANCEL, CONFIRM, RIGHT, SOUTH, START, boot_flash, pulse
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes

NUMBER_CROP = (138, 73, 168, 88)
NAME_CROP = (168, 73, 228, 88)
DETAIL_CROP = (62, 24, 220, 40)

LIST_ROWS = {
    1: ('妙蛙种子', 'b0910bd83e11f332e2d7b0a9c6ca37d8d4bf44874c40b6584bebb80effd445cc',
        '257dbe7e5eb0a0531216c0fd05aff1d4ba5beca1c8a4ae2ee828a7b8ca18c4b5'),
    961: ('三海地鼠', 'cc214bc9549e0242d6d216249d09287feb28d42fa5da31bca8e4cff067132172',
          '306dd11bc9435545e4af74bbe22ea5982083eff52022a6f160af5062ed588042'),
    962: ('下石鸟', '2e799dc0db9d2e073dd793dadbe761e4e1ca72579b0d6e22c50ebf35f88492a1',
          '8dd74d6cac9fa524acf489c4bf6c6697c91a95173f98731b3c2a178c5c2e0f34'),
    999: ('索财灵', 'a97f00abe4776220d537bc31ae3a118a1c15c09f90e98102e77282739cc2fd1c',
          'ce6d1a7bb2036279fbe81c43660a814528ada9f98d684490555f6ec0cf04c412'),
    1000: ('赛富豪', '2aae4de5c404330c2a2e8bad3f6782e8b0efb41b3e09f2d85ae4a27e4be65eaa',
           'aa9aab66eb758897a05436461bb54ad81ea37ab7514cb4b14e321d134104d2a0'),
    1025: ('桃歹郎', 'ad1f753ebd83ce511e93a2e1eb76e50addb8730532af6cf3b20833f10d7a2bd1',
           '48439b6f7ae86f79595c7152e72d7bad4778ae256b710cb034d333a0ebf831be'),
}
DETAIL_ROWS = {1000: '95f335ee592f57e7ce8a13b66d0ef8af69faf30878cf0a1905227d90b0da6b88',
               1025: 'fd0be134358e15cba3316a71b982182b28a917dee3458e4461fabc18af31b205'}


def _index(game, view):
    return int.from_bytes(game.read(view + 0x60E, 2), 'little')


def verify(image, digest, save_path, *, screenshots=None):
    assert sha256(image.read_bytes()).hexdigest() == digest
    save = save_path.read_bytes()
    assert len(save) == FLASH_SIZE + 16
    list_proofs, detail_proofs = [], []
    with TemporaryDirectory(prefix='next95-dex-list-') as directory:
        game = Session(image, Path(directory))
        try:
            boot_flash(game, save[:FLASH_SIZE])
            for button in (START, CONFIRM):
                pulse(game, button, 125)
            view = game.word(DEX_VIEW)
            count, index = struct.unpack('<HH', game.read(view + 0x60C, 4))
            assert count == 1025 and index == 0
            for number, (name, number_hash, name_hash) in LIST_ROWS.items():
                for _ in range((number - 1 - _index(game, view)) // 7):
                    pulse(game, RIGHT)
                for _ in range(number - 1 - _index(game, view)):
                    pulse(game, SOUTH)
                assert _index(game, view) == number - 1
                game.run(60)
                screen = frame(game)
                assert sha256(screen.crop(NUMBER_CROP).tobytes()).hexdigest() == number_hash, (number, 'number')
                assert sha256(screen.crop(NAME_CROP).tobytes()).hexdigest() == name_hash, (number, name)
                list_proofs.append({'number': number, 'name': name, 'number_crop_sha256': number_hash,
                                    'name_crop_sha256': name_hash})
                if screenshots is not None and number in (962, 1000, 1025):
                    screen.save(screenshots / f'dex-list-{number}.png')
                if number in DETAIL_ROWS:
                    list_number = screen.crop(NUMBER_CROP).tobytes()
                    pulse(game, CONFIRM, 125)
                    screen = frame(game)
                    actual = sha256(screen.crop(DETAIL_CROP).tobytes()).hexdigest()
                    assert actual == DETAIL_ROWS[number], (number, 'detail')
                    detail_proofs.append({'number': number, 'name': name, 'heading_crop_sha256': actual})
                    if screenshots is not None:
                        screen.save(screenshots / f'dex-detail-{number}.png')
                    pulse(game, CANCEL, 125)
                    if frame(game).crop(NUMBER_CROP).tobytes() != list_number:
                        pulse(game, CANCEL, 125)
                    assert frame(game).crop(NUMBER_CROP).tobytes() == list_number, (number, 'return to list')
            assert flash_bytes(game) == save[:FLASH_SIZE]
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'list_count': count, 'list_pixels': list_proofs, 'detail_pixels': detail_proofs,
            'flash_unchanged': True}
