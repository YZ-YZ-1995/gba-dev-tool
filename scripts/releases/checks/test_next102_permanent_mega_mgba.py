"""Exercise a next102 permanent Mega through native menus and a real Flash save."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release_tools import ARTIFACTS, write_json
from gba_tool.native_terapagos_art import BATTLE_FLAG
from research_ue56_warp import Session
from test_compact_item_save_mgba import flash_bytes, inventory, latest_complete
from test_native_mega_feraligatr_mgba import MONS, PARTY, choosing, halfword, pulse, snapshot
from test_next36_mega_mgba import KEY_STONE, OPPONENT, TOGGLE_MEGA, await_frames, gift, open_move_menu
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import PARTY_COUNT, boot_flash, idle, position
from test_next90_terastal_selection_mgba import modes
from test_ogerpon_mask_summary_mgba import A, B, DOWN, MAIN, PARTY_SCREEN, START, key
from test_zero_to_hero_mgba import RIGHT


RELEASE = ARTIFACTS / 'ue56-next102-development'
BASE = RELEASE / '究极绿宝石V5.5.1（next102）-含修改器.gba'
BASE_SHA = '8aa2cd6981b763d3e6fb64a9b283faab51cf2868b901a7a59c58ae5f87f97479'
OUTPUT = RELEASE / '究极绿宝石V5.5.1（next102）-含修改器-永久Mega.gba'
ARCHIVE = RELEASE / 'full-dex.sav'
ARCHIVE_SHA = '0cfa3a4af3daca101112979e37b5fc5db3b625113f1338e7222fe731c5293010'

GARCHOMP, MEGA_GARCHOMP, STONE = 498, 946, 347
SAND_VEIL, SAND_FORCE, SAND_ATTACK = 8, 159, 28
RECORD = 100


def _record(game, slot):
    return game.read(PARTY + slot * RECORD, RECORD)


def _stats(raw):
    return tuple(struct.unpack_from('<5H', raw, 90))


def _battle(game):
    game.inject_script(b'\xb6' + struct.pack('<HBH', OPPONENT, 2, 0) + b'\xb7\x02')
    game.run(330)
    await_frames(game, lambda: choosing(game), 3000, 'initial Mega case action', advance=True)
    game.run(40)
    return snapshot(game)


def _prepare(game, flash, *, species=GARCHOMP, stone=STONE):
    boot_flash(game, flash)
    # Replace only the disposable emulator party. Gifts and battle entry are native script commands.
    write(game, PARTY_COUNT, b'\0')
    write(game, PARTY, bytes(RECORD * 6))
    for _ in range(2):
        gift(game, species, 10, stone)
    assert game.read(PARTY_COUNT, 1) == b'\x02'
    if KEY_STONE not in inventory(game):
        game.inject_script(b'\x44' + struct.pack('<HH', KEY_STONE, 1) + b'\x02')
        game.run(25)
    return _record(game, 0), _record(game, 1)


def _leave(game):
    for button in (DOWN, RIGHT, A):
        key(game, button)
    await_frames(game, lambda: not game.read(BATTLE_FLAG, 1)[0] & 2,
                 3200, 'continued to the overworld', advance=True)
    game.run(80)
    assert idle(game), game.status()


def _remove_held_stone(game, *, stone=STONE):
    original_bag = inventory(game)
    game.inject_script(b'\x29\x60\x08\x02')
    game.run(3)
    key(game, START)
    menu = game.state()
    key(game, A)
    if game.word(MAIN) != PARTY_SCREEN:
        game.restore(menu)
        key(game, DOWN)
        key(game, A)
    assert game.word(MAIN) == PARTY_SCREEN
    # First party member, action menu, held-item submenu, then Take.
    for button in (A, DOWN, DOWN, A, DOWN, A):
        key(game, button)
    assert halfword(game, PARTY + 34) == 0
    expected_bag = {**original_bag, stone: original_bag.get(stone, 0) + 1}
    assert inventory(game) == expected_bag
    for button in (A, B, B, B):
        key(game, button)
    assert idle(game), game.status()


def _classic(game, flash, final_species):
    starting, backup = _prepare(game, flash)
    first = _battle(game)
    assert first['stats'][0] == GARCHOMP and first['ability'] == SAND_VEIL, first
    # Use its naturally learned, non-damaging third move so the bout stays open.
    assert halfword(game, MONS + 16) == SAND_ATTACK
    open_move_menu(game)
    pulse(game, TOGGLE_MEGA)
    assert modes(game) == 4
    pulse(game, DOWN)
    pulse(game, A, 1)
    await_frames(game, lambda: choosing(game), 6500, 'action menu after Mega Sand Attack', advance=True)
    game.run(40)
    evolved = snapshot(game)
    assert evolved['party_species'] == evolved['stats'][0] == MEGA_GARCHOMP, evolved
    assert evolved['ability'] == SAND_FORCE
    assert tuple(evolved['party_stats']) != _stats(starting)
    _leave(game)
    returned = _record(game, 0)
    assert halfword(game, PARTY + 32) == final_species, (final_species, snapshot(game))
    assert _record(game, 1) == backup
    expected_stats = _stats(starting) if final_species == GARCHOMP else tuple(evolved['party_stats'])
    assert _stats(returned) == expected_stats
    return {'initial_species': GARCHOMP, 'mega_species': MEGA_GARCHOMP, 'mega_ability': SAND_FORCE,
            'field_species': final_species, 'field_stats': expected_stats, 'backup_species': GARCHOMP}


def _save(game, initial_generation):
    # This checked-in archive shows Pokémon, Bag, Trainer, and then Save.
    for button in (START, DOWN, DOWN, DOWN, A):
        key(game, button)
    assert not idle(game) and game.word(MAIN) == 0x08085E5D
    for _ in range(12):
        key(game, A)
        saved = flash_bytes(game)
        if idle(game) and latest_complete(saved)[0] > initial_generation:
            return saved
    raise AssertionError('The in-game Save menu did not commit a new Flash generation')


def verify(image, digest, *, previous=BASE, archive=ARCHIVE):
    image, previous, archive = map(Path, (image, previous, archive))
    payload, baseline, source = image.read_bytes(), previous.read_bytes(), archive.read_bytes()
    assert sha256(payload).hexdigest() == digest
    assert sha256(baseline).hexdigest() == BASE_SHA and sha256(source).hexdigest() == ARCHIVE_SHA
    start_flash = source[:0x20000]
    with TemporaryDirectory(prefix='next102-permanent-mega-') as temporary:
        directory = Path(temporary)
        game = Session(previous, directory)
        try:
            stock = _classic(game, start_flash, GARCHOMP)
        finally:
            game.close()

        game = Session(image, directory)
        try:
            permanent = _classic(game, start_flash, MEGA_GARCHOMP)
            _remove_held_stone(game)
            retained, untouched = _record(game, 0), _record(game, 1)
            assert halfword(game, PARTY + 32) == MEGA_GARCHOMP
            checkpoint_position = position(game)
            expected_bag = inventory(game)
            saved = _save(game, latest_complete(start_flash)[0])
            saved_counter, saved_slot, _ = latest_complete(saved)
        finally:
            game.close()

        game = Session(image, directory)
        try:
            boot_flash(game, saved)
            assert flash_bytes(game) == saved and position(game) == checkpoint_position
            assert _record(game, 0) == retained and _record(game, 1) == untouched
            assert inventory(game) == expected_bag
            second = _battle(game)
            assert second['stats'][0] == MEGA_GARCHOMP and second['ability'] == SAND_FORCE, second
            assert second['item'] == 0 and second['party_stats'] == list(permanent['field_stats']), second
            _leave(game)
            assert _record(game, 0) == retained and _record(game, 1) == untouched
        finally:
            game.close()

    assert image.read_bytes() == payload and previous.read_bytes() == baseline and archive.read_bytes() == source
    return {
        'status': 'pass', 'rom_sha256': digest, 'baseline_rom_sha256': BASE_SHA, 'archive_sha256': ARCHIVE_SHA,
        'emulator': 'mGBA libretro', 'original': stock, 'permanent_mega': permanent,
        'held_stone_taken_via_menu': True, 'saved_generation': {'counter': saved_counter, 'slot': saved_slot},
        'cold_loaded_species': MEGA_GARCHOMP, 'cold_loaded_item': 0,
        'next_battle_species': second['stats'][0], 'next_battle_ability': second['ability'],
        'archive_unchanged': True,
    }


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('sha256')
    parser.add_argument('--rom', type=Path, default=OUTPUT)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = verify(args.rom, args.sha256)
    if args.report:
        write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=True))
