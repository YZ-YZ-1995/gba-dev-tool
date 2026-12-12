"""Verify the next102 in-game editor and its retired item slots in mGBA."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next102_modifier import OUTPUT
from release_tools import write_json
from research_ue56_warp import Session
from test_milk_drink_mgba import seed_ram
from test_next42_kubfu_mgba import NORTH, SOUTH
from test_next101_modifier_item_preview_mgba import CURRENT_ITEM, ITEM_ROWS, open_item_list
from test_v551_modifier_mgba import press
from verify_next101_modifier import verify as verify_editor


def verify_retired_items(image, digest, screenshots=None):
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    retired = set(range(754, 768))
    selected = []
    with TemporaryDirectory(prefix='next102-modifier-items-') as directory:
        folder = Path(directory)
        fixture = folder / 'candidate.gba'
        fixture.write_bytes(payload)
        game = Session(fixture, folder)
        try:
            open_item_list(game)
            # Seek just before the boundary. Native scrolling rebuilds every tested row.
            seed_ram(game, ITEM_ROWS, struct.pack('<7H', *range(747, 754)))
            for direction in (SOUTH,) * 6 + (NORTH,):
                press(game, direction)
                selected.append(struct.unpack('<H', game.read(CURRENT_ITEM, 2))[0])
                rows = struct.unpack('<7H', game.read(ITEM_ROWS, 14))
                assert retired.isdisjoint(rows), (selected, rows)
            assert selected == [749, 750, 751, 752, 753, 768, 753], selected
            if screenshots is not None:
                screenshots.mkdir(parents=True, exist_ok=True)
                game.screenshot(screenshots / 'modifier-retired-item-boundary.png')
        finally:
            game.close()
    assert image.read_bytes() == payload
    return {'status': 'pass', 'rom_sha256': digest, 'retired_slots': sorted(retired),
            'native_selection_sequence': selected, 'user_save_used': False}


def verify(image, screenshots=None, *, archive=None, archive_sha=None):
    report = verify_editor(image, screenshots, archive=archive, archive_sha=archive_sha)
    report['checks']['retired_items'] = verify_retired_items(image, report['rom_sha256'], screenshots)
    return report


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('rom', nargs='?', type=Path, default=OUTPUT)
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--archive-sha')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if (args.archive is None) != (args.archive_sha is None):
        parser.error('--archive and --archive-sha must be supplied together')
    report = verify(args.rom, args.screenshots, archive=args.archive, archive_sha=args.archive_sha)
    if args.report is not None:
        write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=True))
