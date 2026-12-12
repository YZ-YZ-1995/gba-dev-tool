"""Exercise Next90's native Tera items, Oldale checkout and save reload."""

from hashlib import sha256

from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool import native_terastal_items as tera
from research_ue56_warp import Session
from test_item_icons_ui_mgba import MART, MAIN_CALLBACK, assert_displayed
from test_next36_mega_mgba import PARTY, STATE, gift, pulse
from test_next37_ability_update_mgba import write
from test_next41_tandemaus_mgba import BAG_ITEMS, start as start_high_level
from test_next42_kubfu_mgba import (
    CANCEL, CONFIRM, NORTH, SAVE_1, SOUTH, START, await_scene, boot_flash, field_ready, idle, position, save,
)
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2
from test_next46_dex_encounters_mgba import feature as encounters, test_one as catch_encounter
from test_next50_dlc_evolution_sites_mgba import amount, inject, money
from test_next86_shop_mgba import inventory
from test_oinkologne_pc_mgba import BOX_SIZE, PC_MAIN, STORAGE_PTR, open_pc
from test_shop_descriptions_mgba import APPROACH, DEX_FLAG, OLDALE, SITES, _open_buy, flag, setup


def use(game, item, *, expected, remaining):
    before = game.read(PARTY, 100)
    bag, count = game.word(BAG_ITEMS), game.read(BAG_ITEMS + 4, 1)[0]
    items = [ident for ident, _ in struct.iter_unpack('<HH', game.read(bag, count * 4)) if ident]
    for key in (START, CONFIRM, *([SOUTH] * items.index(item)), CONFIRM, CONFIRM, CONFIRM):
        pulse(game, key, 95)
    for _ in range(12):
        pulse(game, CONFIRM, 95)
    after = game.read(PARTY, 100)
    assert (after[tera.BOX_FIELD], amount(game, item)) == (expected, remaining)
    assert before[:tera.BOX_FIELD] == after[:tera.BOX_FIELD]
    assert before[tera.BOX_FIELD+1:] == after[tera.BOX_FIELD+1:]
    for _ in range(8):
        if field_ready(game) and idle(game):
            break
        pulse(game, CANCEL, 100)
    assert field_ready(game) and idle(game)
    return {'item': item, 'saved_type': expected - tera.TAG if expected else 0, 'remaining': remaining}


def gift_shards(game, item, quantity):
    inject(game, struct.pack('<BHH', 0x44, item, quantity))
    assert amount(game, item) == quantity


def box_round_trip(game):
    gift(game, 4, 55)
    record = game.read(PARTY, BOX_SIZE)
    target = game.word(STORAGE_PTR) + 4
    assert not any(game.read(target, BOX_SIZE))
    open_pc(game, mode=1)
    for _ in range(4):
        pulse(game, CONFIRM, 130)
        if any(game.read(target, BOX_SIZE)):
            break
    assert game.read(target, BOX_SIZE) == record
    for _ in range(4):
        if game.word(MAIN_CALLBACK) != PC_MAIN and idle(game):
            break
        pulse(game, CANCEL, 150)
    await_scene(game, lambda: field_ready(game) and idle(game), 1200, 'return from Oldale PC')
    open_pc(game)
    for _ in range(6):
        pulse(game, CONFIRM, 100)
        if not any(game.read(target, BOX_SIZE)):
            break
    assert not any(game.read(target, BOX_SIZE)) and game.read(PARTY + 100, BOX_SIZE) == record


def evolve(game):
    start_high_level(game)
    gift(game, 1209, 17)
    gift_shards(game, 816, 50)
    use(game, 816, expected=tera.TAG + 11, remaining=0)
    gift_shards(game, 68, 1)
    pulse(game, START, 27)
    for _ in range(6):
        pulse(game, CONFIRM, 50)
    await_scene(game, lambda: game.read(PARTY + 32, 2) == struct.pack('<H', 1210),
                3500, 'native Oinkologne evolution')
    assert game.read(PARTY + tera.BOX_FIELD, 1) == bytes((tera.TAG + 11,))


def buy(game, fixture, item, index, dex, *, quantity=amount):
    setup(game, fixture)
    assert quantity(game, item) == 0
    cash = 100000
    mask = game.word(game.word(SAVE_2) + KEY_OFFSET)
    write(game, game.word(SAVE_1) + 0x490, struct.pack('<I', cash ^ mask))
    inject(game, struct.pack('<BH', 0x29 if dex else 0x2A, DEX_FLAG))
    assert flag(game, DEX_FLAG) == dex and idle(game)
    inject(game, b'\x39' + struct.pack('<BBBHH', *OLDALE, 255, *APPROACH), 240)
    assert position(game) == (*APPROACH, *OLDALE) and idle(game)
    pulse(game, NORTH, 25)
    _open_buy(game)
    for _ in range(index):
        pulse(game, SOUTH, 25)
    assert game.word(MAIN_CALLBACK) == MART
    icon = assert_displayed(game, item, MART)
    for _ in range(8):
        pulse(game, CONFIRM, 75)
        if quantity(game, item):
            break
    expected = 1000 if item == tera.ORB else tera.PRICE
    assert quantity(game, item) == 1 and cash - money(game) == expected
    return {'item': item, 'name': icon['name'], 'paid': expected}


def verify(image, digest):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    cases = []
    with TemporaryDirectory(prefix='next90-tera-items-') as folder:
        directory = Path(folder)
        game = Session(image, directory)
        fixture = STATE.read_bytes()
        try:
            for species, item, quantity, assigned in (
                (1, 816, 49, 0), (tera.OGERPON, tera.STELLAR_SHARD, 50, 0),
                (tera.TERAPAGOS, tera.FIRST_SHARD, 50, 0),
                (tera.TERAPAGOS, tera.STELLAR_SHARD, 50, 25),
                (tera.OGERPON, 819, 50, 13),
            ):
                game.restore(fixture)
                game.run(3)
                gift(game, species, 55)
                assert game.read(PARTY + tera.BOX_FIELD, 1) == b'\0'
                gift_shards(game, item, quantity)
                cases.append(use(game, item, expected=tera.TAG + assigned if assigned else 0,
                                 remaining=0 if assigned else quantity))
            game.restore(fixture)
            game.run(3)
            gift(game, 1, 55)
            gift_shards(game, 816, 100)
            cases.append(use(game, 816, expected=tera.TAG + 11, remaining=50))
            cases.append(use(game, 816, expected=tera.TAG + 11, remaining=50))
            gift_shards(game, tera.STELLAR_SHARD, 50)
            cases.append(use(game, tera.STELLAR_SHARD, expected=tera.TAG + 25, remaining=0))
            assigned = game.state()
            box_round_trip(game)
            game.restore(assigned)
            flash = save(game)
        finally:
            game.close()
        game = Session(image, directory)
        try:
            boot_flash(game, flash)
            assert game.read(PARTY + tera.BOX_FIELD, 1) == bytes((tera.TAG + 25,))
            gift_shards(game, tera.ORB, 1)
            cases.append(use(game, tera.ORB, expected=0, remaining=1))
            cases.append(use(game, tera.ORB, expected=0, remaining=1))
            purchases = []
            for dex, (site, _, _) in enumerate(SITES):
                entries = inventory(payload, site)
                assert entries[-len(tera.ITEMS):] == list(tera.ITEMS)
                for item in (tera.ORB, 816, tera.STELLAR_SHARD):
                    purchases.append(buy(game, fixture, item, entries.index(item), bool(dex)))
            catch_encounter(game, encounters.SITES[0], flee=False)
            assert game.read(PARTY + 100 + tera.BOX_FIELD, 1) == b'\0'
            evolve(game)
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'bag_cases': cases, 'cold_saved_type': 25,
            'native_box_deposit_and_withdrawal': True,
            'native_capture_type': 0, 'evolution_preserved_type': True,
            'oldale_purchases': purchases, 'user_save_used': False}
