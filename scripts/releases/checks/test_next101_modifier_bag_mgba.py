"""Check the modifier key item's native bag description and sprite."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next101_modifier import DESCRIPTION, ITEM, ITEM_ICON_SOURCE, ITEM_NAME
from research_ue56_warp import Session
from test_item_icons_ui_mgba import BAG, assert_displayed, icon_pair, setup
from test_item_panel_descriptions_mgba import description_frame
from test_shop_descriptions_mgba import _description
from test_v551_modifier_mgba import CONFIRM, LEFT, SOUTH, START, STATE, inject, press


def verify_bag(image, digest, screenshots=None):
    payload = Path(image).read_bytes()
    assert sha256(payload).hexdigest() == digest
    assert _description(payload, ITEM) == DESCRIPTION.replace('\n', '{换行}')
    assert icon_pair(payload, ITEM) == icon_pair(payload, ITEM_ICON_SOURCE)
    assert icon_pair(payload, ITEM) != icon_pair(payload, 0)
    screenshot = None
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
        screenshot = screenshots / 'modifier-bag-item.png'

    with TemporaryDirectory(prefix='next101-modifier-bag-') as temporary:
        directory = Path(temporary)
        rom = directory / 'fixture.gba'
        rom.write_bytes(payload)
        game = Session(rom, directory)
        try:
            setup(game, STATE.read_bytes())
            inject(game, struct.pack('<BHH', 0x44, ITEM, 1))
            press(game, START, CONFIRM, LEFT, SOUTH)
            icon = assert_displayed(game, ITEM, BAG)
            description = description_frame(game, 'bag', screenshot)
            assert icon['name'] == ITEM_NAME
            assert len(description['lines']) == 2
            assert all(line['right'] <= 103 for line in description['lines'])
        finally:
            game.close()
    return {'status': 'pass', 'rom_sha256': digest, 'icon': icon,
            'description': description, 'user_save_used': False}
