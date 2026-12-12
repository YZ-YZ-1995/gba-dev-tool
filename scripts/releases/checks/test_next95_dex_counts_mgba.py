"""Check expanded National Pokédex totals and digit sprites with the native browser."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_dex_entries, native_dex_legacy_flags as legacy
from research_ue56_warp import Session
from test_next37_ability_update_mgba import write
from test_next37_dex_text_mgba import DEX_VIEW
from test_next42_kubfu_mgba import CONFIRM, START, boot_flash, pulse
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes
from verify_startup_notice import mapped_read

SAVE1, SEEN, CAUGHT = 0x03005D8C, 0x560, 0x5D8
DIGIT_FIRST_TILE, DIGIT_STEP = 176, 2


def _set_flags(game, seen, caught):
    save1, save2 = game.word(SAVE1), game.word(legacy.SB2_POINTER)
    for numbers, standard, extra in ((seen, SEEN, legacy.SEEN), (caught, CAUGHT, legacy.CAUGHT)):
        standard_bits, extra_bits = bytearray(120), bytearray(15)
        for number in numbers:
            if number < native_dex_entries.FIRST:
                bitmap, slot = standard_bits, number
            else:
                bitmap, slot = extra_bits, number - native_dex_entries.FIRST
            byte, bit = divmod(slot, 8)
            bitmap[byte] |= 1 << bit
        write(game, save1 + standard, bytes(standard_bits))
        write(game, save2 + extra, bytes(extra_bits))


def _digits(game, y):
    digits = {}
    for a0, a1, a2, _ in struct.iter_unpack('<4H', mapped_read(game, 0x07000000, 0x400)):
        x, tile = a1 & 0x1FF, a2 & 0x3FF
        if a0 & 0x300 != 0x200 and a0 & 0xFF == y and x in (28, 36, 44, 52):
            digit, remainder = divmod(tile - DIGIT_FIRST_TILE, DIGIT_STEP)
            assert 0 <= digit <= 9 and not remainder and x not in digits, (x, y, tile)
            digits[x] = str(digit)
    return ''.join(digits[x] for x in sorted(digits)), sorted(digits)


def verify(image, digest, save_path):
    assert sha256(image.read_bytes()).hexdigest() == digest
    source = save_path.read_bytes()
    assert len(source) == FLASH_SIZE + 16
    last = native_dex_entries.LAST
    partial_seen = (1, 905, 906, 961, last)
    partial_caught = (1, 906, last)
    cases = (
        ('full', None, None, (last, last)),
        ('no_caught_entries', (1,), (), (1, 0)),
        ('partial', partial_seen, partial_caught, (len(partial_seen), len(partial_caught))),
        ('four_digits', range(1, 1001), range(1, 1000), (1000, 999)),
    )
    proof = {}
    with TemporaryDirectory(prefix='next95-dex-counts-') as directory:
        game = Session(image, Path(directory))
        try:
            boot_flash(game, source[:FLASH_SIZE])
            original = game.state()
            for name, seen, caught, expected in cases:
                game.restore(original)
                if seen is not None:
                    _set_flags(game, seen, caught)
                for key in (START, CONFIRM):
                    pulse(game, key, 125)
                view = game.word(DEX_VIEW)
                counts = struct.unpack('<HH', game.read(view + 0x61A, 4))
                assert counts == expected, (name, counts, expected)
                displayed = [_digits(game, y) for y in (47, 83)]
                labels = [value for value, _ in displayed]
                assert labels == list(map(str, expected)), (name, displayed, expected)
                for text, coordinates in displayed:
                    assert coordinates == [28, 36, 44, 52][-len(text):], (name, displayed)
                if name == 'full':
                    assert [_digits(game, y)[0] for y in (37, 73)] == ['201', '201']
                assert flash_bytes(game) == source[:FLASH_SIZE]
                proof[name] = {'seen': counts[0], 'caught': counts[1], 'rendered': labels,
                               'digit_sprite_x': [coordinates for _, coordinates in displayed]}
        finally:
            game.close()
    assert save_path.read_bytes() == source
    return {'status': 'pass', 'rom_sha256': digest, 'emulator': 'mGBA',
            'save_sha256': sha256(source).hexdigest(), 'cases': proof}
