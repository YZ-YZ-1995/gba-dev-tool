"""Check the next91 crystal descriptions in the native Bag and Poké Mart."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next91 import ORIGINAL
from gba_tool.adapters import decode_text
from gba_tool.native_terastal_items import ITEMS, ORB, REFLOWED_DESCRIPTIONS, STELLAR_SHARD, _description_index
from test_item_icons_ui_mgba import MAIN_CALLBACK, MART, STATE, Session, assert_displayed, bag_icon, setup
from test_item_panel_descriptions_mgba import description_frame
from test_next42_kubfu_mgba import SOUTH, pulse
from test_shop_descriptions_mgba import SCRIPT, _description, _open_buy


def _panels(path, items):
    with TemporaryDirectory(prefix='next91-item-text-') as folder:
        game = Session(path, Path(folder))
        try:
            fixture = STATE.read_bytes()
            rows = {item: {'description': _description(game.payload, item)} for item in items}
            for item in items:
                bag_icon(game, fixture, item)
                rows[item]['bag'] = description_frame(game, 'bag')
            for start in range(0, len(items), 3):
                subset = items[start:start + 3]
                setup(game, fixture)
                inventory = struct.pack('<4H', *subset, *([0] * (4 - len(subset))))
                game.inject_script(b'\x86' + struct.pack('<I', SCRIPT + 6) + b'\x02' + inventory + b'\0\x02')
                game.run(240)
                _open_buy(game)
                for index, item in enumerate(subset):
                    if index:
                        pulse(game, SOUTH, 45)
                    assert game.word(MAIN_CALLBACK) == MART
                    assert_displayed(game, item, MART)
                    rows[item]['shop'] = description_frame(game, 'mart')
            return rows
        finally:
            game.close()


def verify(image, digest):
    assert sha256(image.read_bytes()).hexdigest() == digest
    old = _panels(ORIGINAL, (ORB, 816, STELLAR_SHARD))
    new = _panels(image, ITEMS)
    for item, row in new.items():
        assert row['description'] == decode_text(REFLOWED_DESCRIPTIONS[_description_index(item)])
        for menu in ('bag', 'shop'):
            lines = row[menu]['lines']
            assert len(lines) == 2 and max(line['right'] for line in lines) <= 103, (item, menu, lines)
            if item in old:
                assert max(line['right'] for line in old[item][menu]['lines']) >= 108
                assert row[menu]['sha256'] != old[item][menu]['sha256']
    return {'status': 'pass', 'rom_sha256': digest, 'items_checked_in_each_panel': len(new),
            'old_clipping_reproduced': list(old), 'items': new}
