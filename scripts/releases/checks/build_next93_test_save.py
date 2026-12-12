"""Supply Z-Move and Dynamax items in a verified copy of the next92 save."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from add_next86_collection_bag import PC_POCKET, RANGES, snapshot as bag_snapshot
from build_next81_box_save import open_save
from build_next86_collection_save import snapshot as save_snapshot
from gba_tool.project import atomic_write
from probe_item_compaction_save import SAVE, encode_slots, rows_at
from research_ue56_warp import Session
import research_ue56_save_stream as native
from test_item_icons_ui_mgba import record
from test_next42_kubfu_mgba import boot_flash
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes, latest_complete, snapshot, verify_bag_screens

Z_RING, DYNAMAX_BAND, MAX_MUSHROOMS, WISHING_PIECE = 622, 701, 87, 702
TYPE_CRYSTALS = range(623, 641)

SPECIES_CRYSTALS = (654, 655, 657)
SUPPLY = {Z_RING: 1, DYNAMAX_BAND: 1, MAX_MUSHROOMS: 10, WISHING_PIECE: 3,
          **dict.fromkeys((*TYPE_CRYSTALS, *SPECIES_CRYSTALS), 1)}
DEPOSIT = (*range(599, 616), *range(850, 857))


def build(rom, source, output):
    rom, source, output = map(Path, (rom, source, output))
    if len({path.resolve() for path in (rom, source, output)}) != 3 or output.exists():
        raise ValueError('Use distinct ROM, source save and unused output paths')
    payload, original = rom.read_bytes(), source.read_bytes()
    assert len(original) == FLASH_SIZE + 16
    previous_rom, native.ROM = native.ROM, payload
    try:
        machine = open_save(original)
        expected = [bytearray(region) for region in save_snapshot(machine)]
        key, = struct.unpack('<H', machine.read(native.SB2 + 0xAC, 2))
        pockets = [(address, capacity, 0 if index == PC_POCKET else key)
                   for index, (address, capacity) in enumerate(RANGES)]
        before = [rows_at(machine, *pocket) for pocket in pockets]
        after = [dict(rows) for rows in before]
        assert all(len(planned) == len(rows) for planned, rows in zip(after, before, strict=True))
        transferred = []
        for item in DEPOSIT:
            name, pocket = record(payload, item)
            assert pocket == 1
            quantity = after[0].pop(item)
            after[PC_POCKET][item] = after[PC_POCKET].get(item, 0) + quantity
            transferred.append({'id': item, 'name': name, 'quantity': quantity})
        supplied = []
        for item, minimum in SUPPLY.items():
            name, pocket = record(payload, item)
            assert pocket == (5 if item in (Z_RING, DYNAMAX_BAND) else 1)
            quantity = after[pocket - 1].get(item, 0)
            if quantity < minimum:
                after[pocket - 1][item] = minimum
                supplied.append({'id': item, 'name': name, 'quantity': minimum - quantity, 'pocket': pocket})

        for index, ((address, capacity, mask), old, new) in enumerate(zip(pockets, before, after, strict=True)):
            assert len(new) < capacity and all(0 < quantity <= 999 for quantity in new.values())
            if list(new.items()) == old:
                continue
            raw = encode_slots(new.items(), capacity, mask)
            region, start = (0, native.SB1) if index == PC_POCKET else (3, native.EXTRA)
            offset = address - start
            assert 0 <= offset <= len(expected[region]) - len(raw)
            expected[region][offset:offset + len(raw)] = raw
            machine.cpu.mem_write(address, raw)
        planned_bag = bag_snapshot(machine)
        assert save_snapshot(machine) == tuple(expected)
        assert machine.call(SAVE, 0xFFFF, native.RAM_LOCATIONS) == 1
        copy = b''.join(bytes(machine.flash[index]) for index in range(32)) + original[FLASH_SIZE:]
        assert latest_complete(copy[:FLASH_SIZE])[0] == latest_complete(original[:FLASH_SIZE])[0] + 1
        reopened = open_save(copy)
        assert save_snapshot(reopened) == tuple(expected) and bag_snapshot(reopened) == planned_bag
    finally:
        native.ROM = previous_rom

    with TemporaryDirectory(prefix='next93-test-save-') as directory:
        roster = []
        for candidate, flash in ((False, original), (True, copy)):
            game = Session(rom, Path(directory))
            try:
                boot_flash(game, flash[:FLASH_SIZE])
                assert flash_bytes(game) == flash[:FLASH_SIZE]
                state = snapshot(game)
                roster.append(state)
                if candidate:
                    screens = verify_bag_screens(game, (Z_RING, DYNAMAX_BAND, 623, 654, MAX_MUSHROOMS, WISHING_PIECE))
            finally:
                game.close()
    bag_before, bag_after = (state.pop('bag') for state in roster)
    inventory = Counter(bag_before)
    inventory.subtract({row['id']: row['quantity'] for row in transferred})
    inventory.update({row['id']: row['quantity'] for row in supplied})
    assert roster[0] == roster[1] and +inventory == bag_after
    assert source.read_bytes() == original
    atomic_write(output, copy)
    return {'status': 'pass', 'rom_sha256': sha256(payload).hexdigest(),
            'source_save_sha256': sha256(original).hexdigest(), 'save_sha256': sha256(copy).hexdigest(),
            'supplied': supplied, 'deposited_in_pc': transferred,
            'free_slots': [capacity - len(rows) for (_, capacity, _), rows in zip(pockets, after, strict=True)],
            'flash_generation': latest_complete(copy[:FLASH_SIZE])[0],
            'bag_screens': screens, 'cold_flash_reload': True, 'rtc_preserved': True,
            'party_storage_position_and_progress_preserved': True}
