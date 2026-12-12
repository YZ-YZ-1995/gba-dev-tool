"""Continue each packaged V5.5.1 sample in mGBA and read its party and Pokédex."""

from argparse import ArgumentParser
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_next103 import SAVE_SHA, checked
from build_next107 import PROOF, VERSION
from edition_release import EDITIONS, release_directory
from research_ue56_warp import Session
from test_next37_dex_text_mgba import DEX_VIEW
from test_next42_kubfu_mgba import CONFIRM, PARTY_COUNT, START, boot_flash, pulse
from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes


def verify(directory, *, version=VERSION, proof_name=PROOF):
    proof = json.loads((release_directory(version) / proof_name).read_bytes())
    results = {}
    for edition, (previous_name, _) in EDITIONS.items():
        image = directory / previous_name.replace('（next103）', '')
        digest = proof['editions'][edition]['rom_sha256']
        sample = checked(image.with_suffix('.sav'), SAVE_SHA)
        flash = sample[:FLASH_SIZE]
        with TemporaryDirectory(prefix='v551-sample-') as temporary:
            isolated = Path(temporary) / 'game.gba'
            isolated.write_bytes(checked(image, digest))
            game = Session(isolated, isolated.parent)
            try:
                boot_flash(game, flash)
                party = game.read(PARTY_COUNT, 1)[0]
                for key in (START, CONFIRM):
                    pulse(game, key, 125)
                view = game.word(DEX_VIEW)
                seen, caught = struct.unpack('<HH', game.read(view + 0x61A, 4))
                if (party, seen, caught) != (5, 1025, 1025) or flash_bytes(game) != flash:
                    raise ValueError(f'{edition}: unexpected party, Pokédex or Flash after Continue')
            finally:
                game.close()
        results[edition] = {'rom_sha256': digest, 'party': party, 'seen': seen, 'caught': caught}
    return {'status': 'pass', 'emulator': 'mGBA libretro', 'sample_sha256': SAVE_SHA, 'editions': results}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--version', type=int, default=VERSION)
    parser.add_argument('--proof-name', default=PROOF)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory, version=args.version, proof_name=args.proof_name), indent=2))
