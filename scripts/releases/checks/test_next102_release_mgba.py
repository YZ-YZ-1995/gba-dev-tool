"""Validate the next102 standard release using native getters and mGBA."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

RELEASE_SCRIPTS = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(RELEASE_SCRIPTS))

from release_tools import ARTIFACTS, ROOT, write_json
from gba_tool import native_next102_ability_names as abilities
from gba_tool.adapters import decode_text
from next102_save import FLASH_SIZE, GENERATION_SIZE, ITEM_MAP, migrate
from research_next100_dondozo_damage_mgba import WATERFALL, start_battle, trace_turn
import research_ue56_save_stream as native
from research_ue56_warp import Session
from test_compact_item_save_mgba import flash_bytes, latest_complete
from test_next42_kubfu_mgba import boot_flash
from test_next86_roster_save_mgba import snapshot, verify_bag_screens
from test_next93_berry_tags_mgba import (
    BAG, CANCEL, CONFIRM, MAIN_CALLBACK, NO_TAG_ACTIONS, SOUTH, STATE,
    TAG_ACTIONS, TAG_CALLBACK, _open, _tag, pulse,
)
from test_next99_startup_notice_mgba import boot


ROM_NAME = '究极绿宝石V5.5.1.gba'
SOURCE = ARTIFACTS / 'ue56-next101-development' / ROM_NAME
SOURCE_SHA = '897a89c6bb29ed8fdca6c75d6e0f0c0cfc2a2fac89774c0b893de461ba8f3bc5'
SOURCE_SAVE = SOURCE.with_suffix('.sav')
FULL_DEX = ROOT / 'outputs' / '究极绿宝石V5.5.1交付' / SOURCE_SAVE.name
RELEASE = ARTIFACTS / 'ue56-next102-development'
NATIVE_ABILITY_NAME = 0x1D4A0F8
SANITIZE_ITEM = 0xD745C
ITEM_GETTERS = (0xD7474, *(range(0xD7494, 0xD7648, 0x24)))


def _native_getters(before, revised):
    ability_report = abilities.verify(before, revised)
    selected_rom = native.ROM
    try:
        native.ROM = before
        old = native.Experiment()
        native.ROM = revised
        current = native.Experiment()
        names_base = int.from_bytes(revised[0x1C0:0x1C4], 'little')
        stocks = {0, 1, 72, 120, 753, 768, 799, 800, 804, 858, 863} | set(ITEM_MAP.values())
        for ident in sorted(stocks):
            assert current.call(SANITIZE_ITEM, ident) == old.call(SANITIZE_ITEM, ident)
            for getter in ITEM_GETTERS:
                assert current.call(getter, ident) == old.call(getter, ident), (hex(getter), ident)
        for ident in (864, 0xFFFF):
            assert current.call(SANITIZE_ITEM, ident) == old.call(SANITIZE_ITEM, ident) == 0
        results = []
        for high, low in ITEM_MAP.items():
            assert current.call(SANITIZE_ITEM, high) == low
            for getter in ITEM_GETTERS:
                assert current.call(getter, high) == current.call(getter, low), (hex(getter), high, low)
            name = decode_text(current.read(current.call(ITEM_GETTERS[0], high), 14))
            results.append({'old_id': high, 'item_id': low, 'name': name,
                            'hold_effect': current.call(0xD74DC, high),
                            'hold_parameter': current.call(0xD7500, high)})
        controls = {}
        for ident in range(abilities.ABILITY_ROWS):
            address = current.call(NATIVE_ABILITY_NAME, ident)
            assert address == old.call(NATIVE_ABILITY_NAME, ident) == names_base + ident * abilities.NAME_SIZE
            name = current.read(address, abilities.NAME_SIZE)
            if ident in abilities.PLACEHOLDER_IDS:
                assert name[:1] == b'\xff' and not decode_text(name)
            else:
                assert name == old.read(address, abilities.NAME_SIZE)
            if ident in (79, 342):
                controls[ident] = decode_text(name)
        assert controls == {79: '锋锐', 342: '食土'}
    finally:
        native.ROM = selected_rom
    return {'item_aliases': results, 'item_getter_addresses': [hex(address) for address in ITEM_GETTERS],
            'unrelated_item_controls': sorted(stocks), 'ability_names': ability_report,
            'ability_name_getter_count': abilities.ABILITY_ROWS, 'ability_name_controls': controls}


def _isolate_slot(flash, slot):
    other = (1 - slot) * GENERATION_SIZE
    return flash[:other] + b'\xff' * GENERATION_SIZE + flash[other + GENERATION_SIZE:]


def _published_or_staged(name, staging):
    path = RELEASE / name
    return path if path.is_file() else RELEASE / staging


def _continue(rom, directory, flash, *, berries=False):
    game = Session(rom, directory)
    try:
        boot_flash(game, flash)
        assert flash_bytes(game) == flash
        state = snapshot(game)
        screens = verify_bag_screens(game, (141, 142)) if berries else []
        return state, screens
    finally:
        game.close()


def _saves(previous, rom, directory, pairs):
    results = {}
    for label, (start, finish) in pairs.items():
        old, new = start.read_bytes(), finish.read_bytes()
        expected, migration = migrate(old)
        assert expected == new and old[FLASH_SIZE:] == new[FLASH_SIZE:]
        generation_checks = []
        for generation in migration['generations']:
            slot = generation['slot']
            old_flash = _isolate_slot(old[:FLASH_SIZE], slot)
            new_flash = _isolate_slot(new[:FLASH_SIZE], slot)
            assert latest_complete(old_flash)[:2] == latest_complete(new_flash)[:2] == (generation['counter'], slot)
            old_state, _ = _continue(previous, directory, old_flash)
            new_state, screens = _continue(rom, directory, new_flash, berries=slot == 0)
            for initial, target in ITEM_MAP.items():
                if initial in old_state['bag']:
                    old_state['bag'][target] = old_state['bag'].get(target, 0) + old_state['bag'].pop(initial)
            assert new_state == old_state, (label, slot)
            assert new_state['bag'][141] == new_state['bag'][142] == 10
            generation_checks.append({'counter': generation['counter'], 'physical_slot': slot,
                                      'box_occupancy': sum(map(any, new_state['boxes'])),
                                      'party_members': len(new_state['party']) // 100, 'bag_screens': screens})
        assert start.read_bytes() == old and finish.read_bytes() == new
        results[label] = {'migration': migration, 'title_continue': generation_checks}
    return results


def _play(rom, directory):
    _, _, intro_frame, transitions = boot(rom, directory)
    game = Session(rom, directory)
    try:
        fixture = STATE.read_bytes()
        expected = {141: 9, 142: 10, 146: 14}
        for ident, number in expected.items():
            assert _open(game, fixture, [ident]) == TAG_ACTIONS
            pulse(game, CONFIRM, 125)
            assert _tag(game) == number
        assert _open(game, fixture, [715]) == NO_TAG_ACTIONS
        pulse(game, CONFIRM, 125)
        assert game.word(MAIN_CALLBACK) != TAG_CALLBACK
        assert _open(game, fixture, [141, 715, 142, 146]) == TAG_ACTIONS
        pulse(game, CONFIRM, 125)
        for number in (10, 14, 14):
            pulse(game, SOUTH, 125)
            assert _tag(game) == number
        pulse(game, CANCEL, 125)
        assert game.word(MAIN_CALLBACK) == BAG

        checkpoint = start_battle(game, WATERFALL)
        hits = {}
        for label, dyn, move, power in (('ordinary', False, 127, 80), ('dynamax', True, 796, 130)):
            hit = trace_turn(game, checkpoint, dynamax=dyn)['hit']
            assert hit is not None and (hit['move'], hit['power'], hit['foe_level']) == (move, power, 1), hit
            assert hit['foe_hp'] == hit['foe_party_hp'] == 0 and hit['damage'] >= hit['hp_lost'] > 1, hit
            hits[label] = hit
    finally:
        game.close()
    return {'new_game_intro_frame': intro_frame, 'title_and_new_game': transitions,
            'berry_tags': expected, 'without_berry_tag': 715, 'battle_hits': hits}


def verify(rom, digest, pairs, previous=SOURCE):
    rom, previous = Path(rom), Path(previous)
    original, candidate = previous.read_bytes(), rom.read_bytes()
    assert sha256(original).hexdigest() == SOURCE_SHA and sha256(candidate).hexdigest() == digest
    getters = _native_getters(original, candidate)
    with TemporaryDirectory(prefix='next102-standard-') as temporary:
        directory = Path(temporary)
        before, staged = directory / 'previous.gba', directory / 'candidate.gba'
        before.write_bytes(original)
        staged.write_bytes(candidate)
        saves = _saves(before, staged, directory, pairs)
        play = _play(staged, directory)
    assert previous.read_bytes() == original and rom.read_bytes() == candidate
    return {'status': 'pass', 'rom_sha256': digest, 'baseline_sha256': SOURCE_SHA,
            'emulator': 'mGBA libretro', 'native_getters': getters, 'saves': saves, 'gameplay': play}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('sha256')
    parser.add_argument('--rom', type=Path, default=_published_or_staged(ROM_NAME, 'release-staging.gba'))
    parser.add_argument('--collection-source', type=Path, default=SOURCE_SAVE)
    parser.add_argument('--full-dex-source', type=Path, default=FULL_DEX)
    args = parser.parse_args()
    report = verify(args.rom, args.sha256, {
        'collection': (args.collection_source, _published_or_staged(SOURCE_SAVE.name, 'collection-staging.sav')),
        'full_dex': (args.full_dex_source, RELEASE / 'full-dex.sav'),
    })
    path = RELEASE / f'next102-standard-mgba-{args.sha256[:8]}.json'
    if path.is_file():
        saved = json.loads(path.read_bytes())
        assert saved['status'] == 'pass' and saved['rom_sha256'] == args.sha256
    else:
        write_json(path, report)
    print(f'Passed next102 native and mGBA verification: {path.name}', flush=True)
