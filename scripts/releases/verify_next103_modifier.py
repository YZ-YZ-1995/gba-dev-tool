"""Check the next103 in-game modifier, including the expanded species selector."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next103_modifier import OUTPUT, SPECIES_COUNT, STOCK_COUNT
from release_tools import write_json
from research_ue56_warp import Session
from test_milk_drink_mgba import seed_ram
from test_next101_modifier_portrait_mgba import R, rendered_case
from test_next42_kubfu_mgba import PARTY
from test_ogerpon_mask_summary_mgba import MAIN
from test_v551_modifier_mgba import (
    CANCEL, CONFIRM, EDITOR, FIELD, RIGHT, SOUTH, STATE, gift, open_from_item, press,
)
from verify_next102_modifier import verify as verify_previous


EDITOR_STATE = 0x02021EC4
SPECIES_CANDIDATE = EDITOR_STATE + 0x2C


def _species(game, address):
    return struct.unpack('<H', game.read(address, 2))[0]


def _edit_species(game, maximum):
    game.restore(STATE.read_bytes())
    game.run(4)
    gift(game, 25, 25)
    open_from_item(game)
    game.run(120)
    press(game, CONFIRM, R, R, R, R, R, CONFIRM)
    assert game.word(MAIN) == EDITOR and game.read(EDITOR_STATE, 3) == b'\x15\x04\x01'
    assert _species(game, PARTY + 32) == _species(game, SPECIES_CANDIDATE) == 25

    # Skip paging to the boundary. The native keys then select each tested
    # record and the native Apply action writes the final species to the party.
    seed_ram(game, SPECIES_CANDIDATE, struct.pack('<H', STOCK_COUNT - 1))
    press(game, SOUTH)
    assert _species(game, SPECIES_CANDIDATE) == STOCK_COUNT
    seed_ram(game, SPECIES_CANDIDATE, struct.pack('<H', maximum - 1))
    press(game, SOUTH)
    assert _species(game, SPECIES_CANDIDATE) == maximum
    press(game, SOUTH, RIGHT)
    assert _species(game, SPECIES_CANDIDATE) == maximum

    press(game, CANCEL, SOUTH, CONFIRM)
    assert _species(game, PARTY + 32) == maximum
    press(game, CANCEL, CANCEL)
    assert game.word(MAIN) == FIELD and _species(game, PARTY + 32) == maximum
    return {'first_added': STOCK_COUNT, 'upper_limit': maximum, 'applied_species': maximum}


def verify_species(image, digest, *, species=(), screenshots=None):
    rom = image.read_bytes()
    assert sha256(rom).hexdigest() == digest
    maximum = struct.unpack_from('<I', rom, SPECIES_COUNT)[0] - 1
    added = tuple(dict.fromkeys((STOCK_COUNT, *species, maximum)))
    assert all(STOCK_COUNT <= identifier <= maximum for identifier in added)
    if screenshots is not None:
        screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='next103-modifier-species-') as temporary:
        directory = Path(temporary)
        fixture = directory / 'candidate.gba'
        fixture.write_bytes(rom)
        game = Session(fixture, directory)
        try:
            selection = _edit_species(game, maximum)
            portraits = [rendered_case(game, rom, identifier, screenshots, f'species-{identifier}')
                         for identifier in added]
        finally:
            game.close()
    assert image.read_bytes() == rom
    return {'status': 'pass', 'rom_sha256': digest, 'selection': selection, 'portraits': portraits,
            'emulator': 'mGBA libretro', 'user_save_used': False}


def verify_modifier(image, screenshots=None, *, archive=None, archive_sha=None, species=()):
    image = Path(image)
    report = verify_previous(image, screenshots, archive=archive, archive_sha=archive_sha)
    report['checks']['expanded_species'] = verify_species(
        image, report['rom_sha256'], species=species, screenshots=screenshots,
    )
    return report


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('rom', nargs='?', type=Path, default=OUTPUT)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--archive-sha')
    parser.add_argument('--species', type=int, nargs='+', default=())
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if (args.archive is None) != (args.archive_sha is None):
        parser.error('--archive and --archive-sha must be supplied together')
    result = verify_modifier(args.rom, args.screenshots, archive=args.archive, archive_sha=args.archive_sha,
                             species=args.species)
    if args.report is not None:
        write_json(args.report, result)
    print(json.dumps(result, ensure_ascii=True))
