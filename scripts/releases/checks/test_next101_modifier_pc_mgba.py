"""Check modifier acquisition through a real PC interaction on archived saves."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next101_modifier import ITEM, PC_CONFIRMATION, ROOT, RUNTIME_END
from gba_tool.adapters import encode_text
from gba_tool.rom import GBA_BASE
from research_ue56_warp import Session
from test_next42_kubfu_mgba import CONFIRM, NORTH, await_scene, boot_flash, idle, position, pulse, text_pointer
from test_oinkologne_pc_mgba import APPROACH, open_pc
from test_v551_modifier_mgba import bag


R = 11
ARCHIVE = ROOT / 'artifacts/ue56-next101-development/究极绿宝石V5.5.1.sav'
ARCHIVE_SHA = 'ce0fbffca90a2ffca7dca0f604f21234fc1107723b4170135e171a34b7546f58'


def approach_pc(game):
    x, y, group, number = APPROACH
    game.inject_script(b'\x39' + struct.pack('<BBBHH', group, number, 255, x, y) + b'\x02')
    game.run(240)
    assert position(game) == APPROACH and idle(game)
    pulse(game, NORTH, 25)


def press_pc_with_r(game):
    offset = game.payload.index(encode_text(PC_CONFIRMATION), RUNTIME_END)
    game.run(8)
    for frame in range(160):
        game.run(1, (R, CONFIRM) if frame < 4 else ())
        if frame >= 4 and not idle(game) and text_pointer(game) == GBA_BASE + offset:
            break
    else:
        raise AssertionError(('Modifier item confirmation did not appear', game.status()))
    await_scene(game, lambda: idle(game), 420, 'modifier item confirmation')


def grant_from_pc(game):
    approach_pc(game)
    press_pc_with_r(game)
    assert bag(game).get(ITEM) == 1


def verify_pc_access(image, digest, *, archive=ARCHIVE, archive_sha=ARCHIVE_SHA):
    payload = Path(image).read_bytes()
    flash = archive.read_bytes()
    assert sha256(payload).hexdigest() == digest and sha256(flash).hexdigest() == archive_sha
    with TemporaryDirectory(prefix='ue55-modifier-pc-') as temporary:
        directory = Path(temporary)
        isolated = directory / 'fixture.gba'
        isolated.write_bytes(payload)
        game = Session(isolated, directory)
        try:
            boot_flash(game, flash[:0x20000])
            original_bag = bag(game)
            assert ITEM not in original_bag
            field = game.state()
            open_pc(game, mode=2)
            assert bag(game) == original_bag
            game.restore(field)
            grant_from_pc(game)
            expected_bag = {**original_bag, ITEM: 1}
            assert bag(game) == expected_bag
            press_pc_with_r(game)
            assert bag(game) == expected_bag
        finally:
            game.close()
    assert archive.read_bytes() == flash and Path(image).read_bytes() == payload
    return {'status': 'pass', 'rom_sha256': digest, 'old_save_sha256': archive_sha,
            'working_pc_without_r': True, 'r_plus_a_adds_one_key_item': True,
            'repeated_interaction_does_not_duplicate': True, 'user_save_used': False}
