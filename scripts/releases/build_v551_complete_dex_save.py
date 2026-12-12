"""Complete the National Pokédex in a new next94 save using the game's routines."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from release_tools import atomic_write
from build_next81_box_save import open_save
from build_next86_collection_save import snapshot
from gba_tool import native_dex_entries, native_dex_legacy_flags as legacy
from research_ue56_warp import Session
import research_ue56_save_stream as native
from test_next37_dex_text_mgba import DEX_VIEW
from test_next42_kubfu_mgba import CONFIRM, RIGHT, START, boot_flash, flag, pulse
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes, latest_complete

ROM_SHA256 = 'b148e899ca4055e26fb9dc9c8bc7ba3080342ae61d9a89a1c7454d719373ca99'
GET_SET_DEX_FLAG, ENABLE_NATIONAL_DEX, WRITE_FLASH = 0xC0664, 0x9D3E8, 0x152700
DEX_MENU_FLAG, NATIONAL_MODE_FLAG = 0x861, 0x896
FLAGS, SEEN, CAUGHT = 0x1270, 0x560, 0x5D8
NATIONAL_IDS = range(1, native_dex_entries.LAST + 1)


def _counts(machine):
    return [sum(machine.call(GET_SET_DEX_FLAG, number, mode) == 1 for number in NATIONAL_IDS)
            for mode in (0, 1)]


def _verify_browser(rom, flash, expected, screenshot):
    with TemporaryDirectory(prefix='v551-dex-') as directory:
        game = Session(rom, Path(directory))
        try:
            boot_flash(game, flash)
            assert flash_bytes(game) == flash and flag(game, DEX_MENU_FLAG) and flag(game, NATIONAL_MODE_FLAG)
            for index, pointer, start, size in ((0, 0x03005D8C, SEEN, 240),
                                                 (1, legacy.SB2_POINTER, legacy.SEEN, 15),
                                                 (1, legacy.SB2_POINTER, legacy.CAUGHT, 15)):
                assert game.read(game.word(pointer) + start, size) == expected[index][start:start + size]
            for key in (START, CONFIRM):
                pulse(game, key, 125)
            view = game.word(DEX_VIEW)
            count, index = struct.unpack('<HH', game.read(view + 0x60C, 4))
            assert count == len(NATIONAL_IDS) and index == 0
            extension = game.word(view + 0x664)
            rows = game.read(view, 386 * 4) + game.read(extension, (count - 386) * 4)
            assert list(struct.iter_unpack('<HBB', rows)) == [(number, 3, 0) for number in NATIONAL_IDS]
            if screenshot is not None:
                game.screenshot(screenshot)
            for _ in range((count + 6) // 7):
                pulse(game, RIGHT)
            last_index, = struct.unpack('<H', game.read(view + 0x60E, 2))
            assert last_index == count - 1 and flash_bytes(game) == flash
        finally:
            game.close()
    return {'native_list_count': count, 'first': 1, 'last': count,
            'all_rows_in_national_order_with_seen_and_caught': True, 'navigated_to_last_entry': True}


def build(rom, source, output, *, screenshot=None):
    rom, source, output = map(Path, (rom, source, output))
    paths = (rom, source, output) if screenshot is None else (rom, source, output, Path(screenshot))
    if (len({path.resolve() for path in paths}) != len(paths)
            or any(path.exists() or path.is_symlink() for path in paths[2:])):
        raise ValueError('Use distinct paths and unused output destinations')
    payload, original = rom.read_bytes(), source.read_bytes()
    if sha256(payload).hexdigest() != ROM_SHA256 or len(original) != FLASH_SIZE + 16:
        raise ValueError('The verified V5.5.1 ROM and its 128 KiB save with RTC suffix are required')

    previous_rom, native.ROM = native.ROM, payload
    try:
        machine = open_save(original)
        expected = [bytearray(region) for region in snapshot(machine)]
        dex_menu_at = FLAGS + DEX_MENU_FLAG // 8
        if (not expected[0][dex_menu_at] & (1 << (DEX_MENU_FLAG % 8))
                or struct.unpack_from('<I', expected[1], legacy.SIGNATURE)[0] != legacy.MAGIC):
            raise ValueError('The save must already have the Pokédex and migrated V5.5.1 flag storage')
        before = _counts(machine)
        machine.call(ENABLE_NATIONAL_DEX)
        expected[0][FLAGS + NATIONAL_MODE_FLAG // 8] |= 1 << (NATIONAL_MODE_FLAG % 8)
        expected[0][0x1428:0x142A] = b'\x02\x03'
        expected[1][0x19:0x1B] = b'\x01\xDA'
        for number in NATIONAL_IDS:
            machine.call(GET_SET_DEX_FLAG, number, 3)
            if number < native_dex_entries.FIRST:
                index, slot, starts = 0, number, (SEEN, CAUGHT)
            else:
                index, slot, starts = 1, number - native_dex_entries.FIRST, (legacy.SEEN, legacy.CAUGHT)
            byte, bit = divmod(slot, 8)
            for start in starts:
                expected[index][start + byte] |= 1 << bit
        assert snapshot(machine) == tuple(expected)
        assert machine.call(WRITE_FLASH, 0xFFFF, native.RAM_LOCATIONS) == 1
        flash = b''.join(bytes(machine.flash[sector]) for sector in range(32))
        copy = flash + original[FLASH_SIZE:]
        generation = latest_complete(flash)[0]
        assert generation == latest_complete(original[:FLASH_SIZE])[0] + 1
        reloaded = open_save(copy)
        after = _counts(reloaded)
        assert after == [len(NATIONAL_IDS)] * 2 and snapshot(reloaded) == tuple(expected)
    finally:
        native.ROM = previous_rom

    browser = _verify_browser(rom, flash, expected, screenshot)
    assert source.read_bytes() == original
    atomic_write(output, copy)
    return {'status': 'pass', 'rom_sha256': ROM_SHA256, 'source_save_sha256': sha256(original).hexdigest(),
            'save_sha256': sha256(copy).hexdigest(), 'seen_before': before[0], 'caught_before': before[1],
            'seen': after[0], 'caught': after[1], 'flash_generation': generation, 'rtc_preserved': True,
            'only_dex_flags_and_mode_changed': True, 'mgba_national_dex': browser}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('rom', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--screenshot', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.rom, args.source, args.output, screenshot=args.screenshot)))
