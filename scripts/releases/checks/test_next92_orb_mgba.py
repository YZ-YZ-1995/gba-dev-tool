"""Verify the reusable Key Item and the native migration of an older save."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next91 import ROOT, ROM_NAME
from gba_tool.item_addition import ITEM_STRIDE, TABLE_REFERENCES
from gba_tool.native_terastal_items import (
    BOX_FIELD, KEY_IMPORTANCE, KEY_POCKET, KEY_SLOTS, ORB, ORDINARY_SLOTS, PC_SLOTS, TAG,
)
from research_ue56_warp import Session
from test_item_icons_ui_mgba import BAG, assert_displayed, setup
from test_next36_mega_mgba import PARTY, STATE, gift, pulse
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import CANCEL, CONFIRM, RIGHT, SAVE_1, SOUTH, START, boot_flash, field_ready, idle, save
from test_next42_kubfu_mgba import KEY_OFFSET, SAVE_2
from test_next50_dlc_evolution_sites_mgba import inject
from test_next86_shop_mgba import inventory
from test_next90_terastal_items_mgba import buy
from test_shop_descriptions_mgba import SITES

PREVIOUS = ROOT / ROM_NAME
FIRE_SHARD = 816


def _key(game):
    return game.word(game.word(SAVE_2) + KEY_OFFSET) & 0xFFFF


def _count(game, address, count, item, *, encrypted=True):
    key = _key(game) if encrypted else 0
    return sum(amount ^ key for ident, amount in struct.iter_unpack('<HH', game.read(address, count * 4))
               if ident == item)


def _key_amount(game, item):
    return _count(game, KEY_SLOTS, 50, item)


def _orb_layout(game):
    return (_count(game, ORDINARY_SLOTS, 100, ORB), _key_amount(game, ORB),
            _count(game, game.word(SAVE_1) + PC_SLOTS, 50, ORB, encrypted=False))


def _legacy_flash(folder, fixture, *, full=False):
    game = Session(PREVIOUS, folder)
    try:
        setup(game, fixture)
        gift(game, 1, 15)
        write(game, PARTY + BOX_FIELD, bytes((TAG + 11,)))
        inject(game, struct.pack('<BHH', 0x44, ORB, 2))
        inject(game, struct.pack('<BHH', 0x44, FIRE_SHARD, 50))
        write(game, game.word(SAVE_1) + PC_SLOTS, struct.pack('<4H', ORB, 3, 13, 7))
        if full:
            # The migration must keep the legacy stacks when no key slot exists.
            table = struct.unpack_from('<I', game.payload, TABLE_REFERENCES[1])[0] - 0x08000000
            keys = [index for index in range(1, 800) if game.payload[table + index * ITEM_STRIDE + 26] == KEY_POCKET]
            assert len(keys) >= 50
            write(game, KEY_SLOTS, b''.join(struct.pack('<HH', ident, 1 ^ _key(game)) for ident in keys[:50]))
        assert _orb_layout(game) == (2, 0, 3)
        return save(game)
    finally:
        game.close()


def _use(game):
    before = game.read(PARTY, 100)
    key_ids = [ident for ident, _ in struct.iter_unpack('<HH', game.read(KEY_SLOTS, 4 * 50)) if ident]
    for button in (START, CONFIRM):
        pulse(game, button, 95)
    assert_displayed(game, FIRE_SHARD, BAG)
    for button in (*([RIGHT] * (KEY_POCKET - 1)), *([SOUTH] * key_ids.index(ORB))):
        pulse(game, button, 95)
    icon = assert_displayed(game, ORB, BAG)
    for _ in range(3):
        pulse(game, CONFIRM, 95)
    assert game.read(PARTY, 100) == before[:BOX_FIELD] + b'\0' + before[BOX_FIELD + 1:]
    for _ in range(8):
        if field_ready(game) and idle(game):
            break
        pulse(game, CANCEL, 100)
    assert field_ready(game) and idle(game)
    return icon['name']


def verify(image, digest):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    table = struct.unpack_from('<I', payload, TABLE_REFERENCES[1])[0] - 0x08000000
    assert payload[table + ORB * ITEM_STRIDE + 24:table + ORB * ITEM_STRIDE + 28] == bytes((
        KEY_IMPORTANCE, 0, KEY_POCKET, 1))
    fixture = STATE.read_bytes()
    with TemporaryDirectory(prefix='next92-orb-') as directory:
        folder = Path(directory)
        old = _legacy_flash(folder, fixture)
        blocked = _legacy_flash(folder, fixture, full=True)
        game = Session(image, folder)
        try:
            boot_flash(game, old)
            assert _orb_layout(game) == (0, 5, 0)
            assert _count(game, ORDINARY_SLOTS, 100, FIRE_SHARD) == 50
            assert _count(game, game.word(SAVE_1) + PC_SLOTS, 50, 13, encrypted=False) == 7
            name = _use(game)
            assert _orb_layout(game) == (0, 5, 0)
            after = save(game)
        finally:
            game.close()
        game = Session(image, folder)
        try:
            boot_flash(game, after)
            assert _orb_layout(game) == (0, 5, 0)
            assert game.read(PARTY + BOX_FIELD, 1) == b'\0'
            purchases = []
            for dex, (site, _, _) in enumerate(SITES):
                entries = inventory(payload, site)
                purchases.append(buy(game, fixture, ORB, entries.index(ORB), bool(dex), quantity=_key_amount))
                assert _orb_layout(game) == (0, 1, 0)
        finally:
            game.close()
        game = Session(image, folder)
        try:
            boot_flash(game, blocked)
            assert _orb_layout(game) == (2, 0, 3)
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'name': name, 'key_pocket': KEY_POCKET,
            'old_save_moved_from_main_bag_and_pc': 5, 'full_key_pocket_kept_source_copies': True,
            'native_reusable_cancel': True, 'cold_save_after_migration': True, 'oldale_purchases': purchases}
