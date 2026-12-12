"""Cold-load the copied next86 Flash save and check native PC and Bag screens."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.adapters import decode_text
from probe_item_compaction_save import POCKETS
from research_ue56_warp import Session
from test_compact_item_save_mgba import flash_bytes, inventory, latest_complete
from test_item_icons_ui_mgba import BAG, MAIN_CALLBACK, assert_displayed, record
from test_next42_kubfu_mgba import (
    CONFIRM, PARTY, PARTY_COUNT, RIGHT, SOUTH, START, boot_flash, field_ready, idle, position, pulse,
)
from test_oinkologne_pc_mgba import BOX_SIZE, BOX_SLOTS, PC_MAIN, STORAGE_PTR, open_pc, read_display

NEXT86 = 'a1037c781d1c8f3e140132c9dda37fae71f75543b535ddbd2aaad05dd6383ac5'
FLASH_SIZE = 0x20000
BOX_COUNT = 14


def read_mon(raw):
    species, item, exp = struct.unpack_from('<HHI', raw, 32)
    pid, = struct.unpack_from('<I', raw)
    packed_ivs, = struct.unpack_from('<I', raw, 72)
    checksum = sum(struct.unpack_from('<24H', raw, 32)) & 0xffff
    assert species and raw[19] & 3 == 2 and checksum == struct.unpack_from('<H', raw, 28)[0]
    return {'species': species, 'item': item, 'exp': exp, 'nature': pid % 25,
            'pid': pid, 'ability_slot': 2 if raw[30] & 1 else packed_ivs >> 31,
            'ivs': [(packed_ivs >> (i * 5)) & 31 for i in range(6)],
            'moves': list(struct.unpack_from('<4H', raw, 44)), 'pps': list(raw[52:56]),
            'evs': list(raw[56:62]), 'tag': struct.unpack_from('<H', raw, 42)[0],
            'name': decode_text(raw[8:18]).strip()}


def snapshot(game):
    storage = game.word(STORAGE_PTR)
    raw = game.read(storage + 4, BOX_COUNT * BOX_SLOTS * BOX_SIZE)
    boxes = [raw[i:i+BOX_SIZE] for i in range(0, len(raw), BOX_SIZE)]
    count = game.read(PARTY_COUNT, 1)[0]
    return {'boxes': boxes, 'party': game.read(PARTY, count * 100),
            'bag': inventory(game), 'position': position(game),
            'current_box': game.read(storage, 1)[0]}


def verify_box_screens(game, saved):
    open_pc(game, mode=2)
    storage = game.word(STORAGE_PTR)
    pulse(game, START, 100)
    pages = []
    first = saved['current_box']
    for step in range(BOX_COUNT):
        box = (first + step) % BOX_COUNT
        assert game.word(MAIN_CALLBACK) == PC_MAIN and game.read(storage, 1)[0] == box
        occupied = {slot for slot, raw in enumerate(saved['boxes'][box * BOX_SLOTS:(box + 1) * BOX_SLOTS])
                    if any(raw)}
        locations = {(84 + 24 * (slot % 6), 28 + 24 * (slot // 6)) for slot in occupied}
        sprites = {(a1 & 511, a0 & 255) for a0, a1, _, _ in struct.iter_unpack('<4H', read_display(game, 0x07000000))
                   if not a0 & 0xe200 and a1 >> 14 == 2}
        assert locations <= sprites, (box, locations - sprites)
        pages.append({'box': box + 1, 'occupied': len(occupied), 'native_sprites_checked': len(locations)})
        pulse(game, RIGHT, 95)
    return sorted(pages, key=lambda row: row['box'])


def verify_bag_screens(game, desired):
    case = game.state()
    checks = []
    for item in desired:
        name, pocket = record(game.payload, item)
        address, capacity = POCKETS[pocket - 1]
        items = [ident for ident, _ in struct.iter_unpack('<HH', game.read(address, capacity * 4)) if ident]
        game.restore(case)
        game.run(3)
        for key in (START, SOUTH, SOUTH, CONFIRM):
            pulse(game, key, 65)
        assert game.word(MAIN_CALLBACK) == BAG
        for _ in range(pocket - 1):
            pulse(game, RIGHT, 60)
        for _ in range(items.index(item)):
            pulse(game, SOUTH, 12)
        proof = assert_displayed(game, item, BAG)
        assert proof['name'] == name
        checks.append(proof)
    return checks


def save_from_menu(game, counter):
    for key in (START, SOUTH, SOUTH, SOUTH, SOUTH, CONFIRM, CONFIRM, CONFIRM, CONFIRM):
        pulse(game, key, 195)
    for _ in range(8):
        data = flash_bytes(game)
        if field_ready(game) and idle(game) and latest_complete(data)[0] > counter:
            return data
        pulse(game, CONFIRM, 195)
    raise AssertionError('The ordinary Save menu did not commit a new Flash generation')


def verify(rom, source, candidate, roster=None, bag_expected=None):
    rom, source, candidate = map(Path, (rom, source, candidate))
    assert len({p.resolve() for p in (rom, source, candidate)}) == 3
    payload, before, after = rom.read_bytes(), source.read_bytes(), candidate.read_bytes()
    assert sha256(payload).hexdigest() == NEXT86
    assert len(before) == len(after) == FLASH_SIZE + 16 and before[FLASH_SIZE:] == after[FLASH_SIZE:]
    counter, slot, tags = latest_complete(after[:FLASH_SIZE])
    assert counter > latest_complete(before[:FLASH_SIZE])[0] and len(tags) == 14
    with TemporaryDirectory(prefix='next86-cold-pc-') as folder:
        folder = Path(folder)
        path = folder / 'fixture.gba'
        path.write_bytes(payload)
        game = Session(path, folder)
        try:
            boot_flash(game, before[:FLASH_SIZE])
            original = snapshot(game)
        finally:
            game.close()
        game = Session(path, folder)
        try:
            boot_flash(game, after[:FLASH_SIZE])
            assert flash_bytes(game) == after[:FLASH_SIZE]
            cold = snapshot(game)
            checkpoint = game.state()
            assert cold['position'] == original['position'] and cold['party'] == original['party']
            assert all(cold['bag'].get(item, 0) >= amount for item, amount in original['bag'].items())
            additions = []
            for index, (old, raw) in enumerate(zip(original['boxes'], cold['boxes'], strict=True)):
                if any(old):
                    assert raw == old, index
                elif any(raw):
                    additions.append({'slot': index, **read_mon(raw)})
            assert additions
            if roster is not None:
                assert len(additions) == len(roster)
                by_slot = {row['slot']: row for row in additions}
                for index, row in enumerate(roster):
                    observed = by_slot[row.get('slot', additions[index]['slot'])]
                    for field in ('species', 'item', 'moves', 'pps', 'nature', 'ivs', 'evs', 'tag', 'exp',
                                  'pid', 'ability_slot'):
                        if field in row:
                            expected = row[field]
                            if isinstance(expected, tuple):
                                expected = list(expected)
                            assert observed[field] == expected, (index, field, observed[field], expected)
            if bag_expected is not None:
                assert all(cold['bag'].get(int(item), 0) >= amount for item, amount in bag_expected.items())
            pages = verify_box_screens(game, cold)
            game.restore(checkpoint)
            game.run(3)
            selected = [item for item in (120, 245, 246, 769, 770, 771) if item in cold['bag']]
            bag_checks = verify_bag_screens(game, selected)
            game.restore(checkpoint)
            game.run(3)
            resaved = save_from_menu(game, counter)
        finally:
            game.close()
        game = Session(path, folder)
        try:
            boot_flash(game, resaved)
            assert snapshot(game) == cold and flash_bytes(game) == resaved
        finally:
            game.close()
    assert source.read_bytes() == before and candidate.read_bytes() == after and rom.read_bytes() == payload
    return {'status': 'pass', 'rom_sha256': NEXT86, 'source_sha256': sha256(before).hexdigest(),
            'candidate_sha256': sha256(after).hexdigest(), 'cold_title_continue': True,
            'saved_player_position_preserved': True, 'party_preserved': True, 'rtc_preserved': True,
            'original_box_records_preserved': True, 'original_bag_quantities_preserved': True,
            'original_files_written': False, 'active_save_slot': slot, 'save_counter': counter,
            'ordinary_save_and_second_cold_reload': True, 'resaved_counter': latest_complete(resaved)[0],
            'box_screens': pages, 'added_box_records': len(additions), 'bag_addition_kinds': sum(
                amount > original['bag'].get(item, 0) for item, amount in cold['bag'].items()),
            'bag_items': cold['bag'], 'bag_screen_items': bag_checks,
            'mega_bracelet_visible': any(row['id'] == 120 and row['name'] == 'Mega手环' for row in bag_checks),
            'checked_box_records': additions, 'expected_roster_compared': roster is not None,
            'expected_bag_compared': bag_expected is not None}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('rom', 'source', 'candidate', 'report'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--expected', type=Path, help='JSON with optional roster and bag keys')
    args = parser.parse_args()
    assert not args.report.exists() and args.report.resolve() not in {
        path.resolve() for path in (args.rom, args.source, args.candidate)}
    data = json.loads(args.expected.read_bytes()) if args.expected else {}
    result = verify(args.rom, args.source, args.candidate, data.get('roster'), data.get('bag'))
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f"mGBA cold load OK; {result['added_box_records']} box records; {result['bag_addition_kinds']} bag additions")
