"""Trim and equip a copy of the verified next90 collection save."""

from collections import Counter
from functools import cache
from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from add_next86_collection_bag import PC_POCKET, RANGES, snapshot as bag_snapshot
from build_next81_box_save import get, open_save
from build_next86_collection_save import BOX_COUNT, BOX_START, SLOTS, snapshot as save_snapshot
from gba_tool.adapters import decode_text
from gba_tool.native_terastal_items import ITEMS, ORB, STELLAR_SHARD
from gba_tool.project import atomic_write
from probe_item_compaction_save import SAVE, encode_slots, rows_at
import research_ue56_save_stream as native
from research_ue56_warp import Session
from test_next42_kubfu_mgba import boot_flash
from test_next86_roster_save_mgba import flash_bytes, latest_complete, snapshot, verify_bag_screens, verify_box_screens

SOURCE_SHA = '7b901e300324c4f1525e4209b2579d54d28c5a9a2d40521db800806cf5479f95'
FLASH_SIZE, PARTY_START, PARTY_COUNT = 0x20000, native.SB1 + 0x238, native.SB1 + 0x234
LIFE_ORB, SHARDS = 533, 100

REMOVE = (13, 88, 89, 92, 756, 801, 802, 803, 810, 811, 812, 813, 814, 841, 842, 843, 859)
DEPOSIT = (667, 668, 669, 670)


def _name(rom, table, ident, stride, width):
    return decode_text(rom[table + ident * stride:table + ident * stride + width]).strip()


def _equip(row, rom, move_table):
    moves = struct.unpack_from('<4H', row, 44)
    categories = [rom[move_table + move * 12 + 10] for move in moves if move]
    if len(categories) == 4 and all(category in (0, 1) for category in categories):
        boost = {0: 186, 1: 554}[categories[0]]
        equipment = (550, 584, 538, 730, LIFE_ORB)
        if len(set(categories)) == 1:
            equipment = (boost, *equipment)
    else:
        equipment = (200, 538, 730, LIFE_ORB)
    return equipment[struct.unpack_from('<I', row)[0] % len(equipment)]


def _put_item(row, item):
    updated = bytearray(row)
    struct.pack_into('<H', updated, 34, item)
    struct.pack_into('<H', updated, 28, sum(struct.unpack_from('<24H', updated, 32)) & 0xFFFF)
    return bytes(updated)


def _roster(machine, rom):
    move_table = struct.unpack_from('<I', rom, 0x1CC)[0] - native.BASE
    species_names = struct.unpack_from('<I', rom, 0x144)[0] - native.BASE

    @cache
    def final(species):
        address = 0x09F0B760 if species == 133 else machine.call(0x1D45238, species)
        assert native.BASE <= address <= native.BASE + len(rom) - 80
        return not any(0 < (method & 0xFF) < 250 and target and target != species
                       for method, _, target, _ in struct.iter_unpack(
                           '<4H', machine.read(address, 80 if species == 133 else 40)))

    count = machine.read(PARTY_COUNT, 1)[0]
    assert count == 6 and not any(machine.read(native.SB1 + 0x3030, 80))
    assert not any(machine.read(native.SB1 + 0x3030 + 0x8C, 80))
    assert machine.read(native.SB1 + 0x3030 + 0x118, 2) == bytes(2)
    boxed, party, removed, previous, equipped = [], [], [], Counter(), Counter()
    for at, stride, slots, result in ((PARTY_START, 100, count, party), (BOX_START, 80, BOX_COUNT * SLOTS, boxed)):
        for slot in range(slots):
            address = at + slot * stride
            record = machine.read(address, stride)
            if not any(record):
                assert stride == 80
            else:
                assert get(machine, address, 5) and not get(machine, address, 4)
                species, held = struct.unpack_from('<HH', record, 32)
                assert (get(machine, address, 11), get(machine, address, 12)) == (species, held)
                previous[held] += 1
                if not final(species):
                    assert stride == 80, 'The source team contains a non-final record'
                    removed.append({'box': slot // SLOTS + 1, 'slot': slot % SLOTS + 1, 'species': species,
                                    'name': _name(rom, species_names, species, 11, 11)})
                    record = bytes(stride)
                    machine.cpu.mem_write(address, record)
                else:
                    replacement = _equip(record, rom, move_table) if held == LIFE_ORB else held
                    equipped[replacement] += 1
                    if replacement != held:
                        record = _put_item(record, replacement)
                        machine.cpu.mem_write(address, record)
                        assert get(machine, address, 12) == replacement
            result.append(record)
    assert sum(previous.values()) == 381 and len(removed) == 52 and sum(map(any, boxed)) == 323
    assert 0 < equipped[LIFE_ORB] < previous[LIFE_ORB] and len(equipped) >= 8
    return boxed, party, removed, previous, equipped


def _bag(machine, rom):
    key, = struct.unpack('<H', machine.read(native.SB2 + 0xAC, 2))
    table = struct.unpack_from('<I', rom, 0xD7490)[0] - native.BASE
    general_address, general_capacity = RANGES[0]
    pc_address, pc_capacity = RANGES[PC_POCKET]
    general = dict(rows_at(machine, general_address, general_capacity, key))
    pc = dict(rows_at(machine, pc_address, pc_capacity, 0))
    removed = {item: general.pop(item) for item in REMOVE}
    deposited = {item: general.pop(item) for item in DEPOSIT}
    for item, quantity in deposited.items():
        pc[item] = pc.get(item, 0) + quantity
    assert not (set(ITEMS) & general.keys())
    assert all(rom[table + item * 44 + 26] == 1 for item in ITEMS)
    supplied = {item: 1 if item == ORB else SHARDS for item in ITEMS}
    general.update(supplied)
    assert len(general) < general_capacity and len(pc) < pc_capacity
    machine.cpu.mem_write(general_address, encode_slots(general.items(), general_capacity, key))
    machine.cpu.mem_write(pc_address, encode_slots(pc.items(), pc_capacity, 0))
    totals = Counter()
    for address, capacity in RANGES[:PC_POCKET]:
        for item, quantity in rows_at(machine, address, capacity, key):
            totals[item] += quantity

    def describe(entries):
        return [{'id': item, 'name': _name(rom, table, item, 44, 14), 'quantity': quantity}
                for item, quantity in entries.items()]

    return totals, {'removed': describe(removed), 'deposited_in_pc': describe(deposited),
                    'supplied': describe(supplied), 'free_ordinary_slots': general_capacity - len(general)}


def _live(image, original, copy, boxed, party, bag):
    with TemporaryDirectory(prefix='next91-collection-ui-') as directory:
        folder = Path(directory)
        game = Session(image, folder)
        try:
            boot_flash(game, original[:FLASH_SIZE])
            original_position = snapshot(game)['position']
        finally:
            game.close()
        game = Session(image, folder)
        try:
            boot_flash(game, copy[:FLASH_SIZE])
            saved = snapshot(game)
            assert saved['position'] == original_position and flash_bytes(game) == copy[:FLASH_SIZE]
            assert saved['boxes'] == boxed and saved['party'] == b''.join(party) and saved['bag'] == bag
            checkpoint = game.state()
            pages = verify_box_screens(game, saved)
            game.restore(checkpoint)
            game.run(3)
            panels = verify_bag_screens(game, (ORB, 816, STELLAR_SHARD))
        finally:
            game.close()
    return {'cold_flash_reload': True, 'map_position_preserved': True, 'pc_pages': pages, 'bag_panels': panels}


def build(rom, source, output):
    rom, source, output = map(Path, (rom, source, output))
    assert len({path.resolve() for path in (rom, source, output)}) == 3 and not output.exists()
    image, original = rom.read_bytes(), source.read_bytes()
    assert sha256(original).hexdigest() == SOURCE_SHA
    native.ROM = image
    machine = open_save(original)
    before = save_snapshot(machine)
    boxed, party, removed, previous, equipped = _roster(machine, image)
    bag, changes = _bag(machine, image)
    expected, expected_bag = save_snapshot(machine), bag_snapshot(machine)
    assert before[1] == expected[1]
    assert before[0][:0x238] == expected[0][:0x238] and before[0][0x560:] == expected[0][0x560:]
    assert before[2][:4] == expected[2][:4] and before[2][0x8344:] == expected[2][0x8344:]
    assert machine.call(SAVE, 0xFFFF, native.RAM_LOCATIONS) == 1
    copy = b''.join(bytes(machine.flash[index]) for index in range(32)) + original[FLASH_SIZE:]
    assert latest_complete(copy[:FLASH_SIZE])[0] > latest_complete(original[:FLASH_SIZE])[0]
    reopened = open_save(copy)
    assert save_snapshot(reopened) == expected and bag_snapshot(reopened) == expected_bag
    proof = _live(rom, original, copy, boxed, party, bag)
    assert source.read_bytes() == original
    atomic_write(output, copy)
    return {'status': 'pass', 'rom_sha256': sha256(image).hexdigest(), 'save_sha256': sha256(copy).hexdigest(),
            'source_sha256': SOURCE_SHA, 'roster': {'party': len(party), 'boxed': sum(map(any, boxed)),
            'removed': removed, 'life_orb_before': previous[LIFE_ORB], 'life_orb_after': equipped[LIFE_ORB],
            'distinct_held_items': len(set(equipped) - {0}), 'held_counts': equipped},
            'bag': changes, 'native_reload': True, 'mgba': proof}
