"""Cold-load the Continue card and verify its rendered Pokédex totals."""

import ctypes
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from build_next81_box_save import open_save
from build_v551_complete_dex_save import CAUGHT, NATIONAL_IDS, WRITE_FLASH
from gba_tool import native_dex_entries as dex, native_dex_legacy_flags as legacy
from gba_tool.native_dex_overview_counts import COUNTER
from research_ue56_warp import Session
import research_ue56_save_stream as native
from test_item_icons_ui_mgba import MAIN_CALLBACK
from test_next37_dex_text_mgba import frame
from test_next42_kubfu_mgba import CONFIRM, START, field_ready, idle
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes

CONTINUE_MENU = 0x0802F6B1
COUNT_CROP = (65, 41, 121, 57)

DISPLAY = {
    1025: '7cf6e392a7ee42f6d24c316a35c2e73d4487e68f6e8f6998b10953ed9dea2678',
    1000: 'fc1c1013cba7fbe89e97e5b1e98efdf16bb4d5687ed7d87bc379c2145ccac60f',
    999: '532a348f2c7e859f67e80bb89f47367f4dffa526e8a1f494ae4ee60c7cfb764e',
    2: '4f621571948ef65852f40b57f047968e01845e1800cb93cdf4c343dbd4f629b6',
    0: '6f6b911cef2e87352321339234c3b6c8bfd2835aea5d17c0973f4c2a11843493',
}


def _flash_with_count(source, count):
    machine = open_save(source)
    assert machine.call(COUNTER, 1) == len(NATIONAL_IDS)
    if count == len(NATIONAL_IDS):
        return source[:FLASH_SIZE]
    regions = ((native.SB1 + CAUGHT, 120), (native.SB2 + legacy.CAUGHT, 15))
    bitmaps = [bytearray(machine.read(*region)) for region in regions]
    for number in range(count + 1, dex.LAST + 1):
        index, slot = (0, number) if number < dex.FIRST else (1, number - dex.FIRST)
        byte, bit = divmod(slot, 8)
        bitmaps[index][byte] &= ~(1 << bit)
    for (start, _), bits in zip(regions, bitmaps, strict=True):
        machine.cpu.mem_write(start, bytes(bits))
    assert machine.call(COUNTER, 1) == count
    assert machine.call(WRITE_FLASH, 0xFFFF, native.RAM_LOCATIONS) == 1
    return b''.join(bytes(machine.flash[sector]) for sector in range(32))


def verify(image, digest, save_path, *, screenshot=None):
    payload, source = image.read_bytes(), save_path.read_bytes()
    assert sha256(payload).hexdigest() == digest and len(source) == FLASH_SIZE + 16
    if screenshot is not None and Path(screenshot).resolve() in (image.resolve(), save_path.resolve()):
        raise ValueError('Screenshot must use its own output path')
    previous_rom, native.ROM = native.ROM, payload
    try:
        fixtures = {number: _flash_with_count(source, number) for number in DISPLAY}
    finally:
        native.ROM = previous_rom

    proofs = []
    with TemporaryDirectory(prefix='next96-continue-count-') as directory:
        for number, flash in fixtures.items():
            game = Session(image, Path(directory))
            try:
                pointer = game.core.retro_get_memory_data(0)
                assert pointer and game.core.retro_get_memory_size(0) == len(flash) == FLASH_SIZE
                ctypes.memmove(pointer, flash, len(flash))
                game.run(1800)
                for hold in (20, 12, 12):
                    game.run(hold, (START,))
                    game.run(300)
                assert game.word(MAIN_CALLBACK) == CONTINUE_MENU
                screen = frame(game)
                rendered = sha256(screen.crop(COUNT_CROP).tobytes()).hexdigest()
                assert rendered == DISPLAY[number], (number, rendered)
                proofs.append({'count': number, 'crop_sha256': rendered})
                if number == len(NATIONAL_IDS):
                    if screenshot is not None:
                        screen.save(screenshot)
                    game.run(12, (CONFIRM,))
                    game.run(600)
                    assert field_ready(game) and idle(game)
                assert flash_bytes(game) == flash
            finally:
                game.close()
    assert save_path.read_bytes() == source
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'save_sha256': sha256(source).hexdigest(), 'continue_card_counts': proofs,
            'full_save_continues_to_field': True, 'flash_unchanged': True}
