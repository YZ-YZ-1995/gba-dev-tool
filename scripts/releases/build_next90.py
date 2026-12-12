"""Replay and test the retained next90 project."""

from argparse import ArgumentParser
from hashlib import sha256
import json

from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, replay, run_tests, write_json
from gba_tool import native_terastal_items as items


ROOT = ARTIFACTS / 'ue56-next90-development'
ROM_NAME = '究极绿5.6-next90-太晶化与星晶化.gba'
CHECKS = ('items', 'battle', 'selection', 'damage', 'species', 'type-lock')


def test(check=None, *, root=ROOT, rom=ROOT / ROM_NAME):
    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    image = rom.read_bytes()
    assert sha256(image).hexdigest() == digest
    for name in (check,) if check else CHECKS:
        if name == 'items':
            from test_next90_terastal_items_mgba import verify

            proof = verify(rom, digest)
            proof['collection'] = verify_collection(rom, digest)
        elif name == 'battle':
            from test_next90_terastal_battle_mgba import verify

            proof = verify(rom, digest)
        elif name == 'selection':
            from test_next90_terastal_selection_mgba import verify

            proof = verify(rom, digest)
        elif name == 'damage':
            from test_next90_terastal_damage import verify

            proof = verify(image, receipt['state'])
        elif name == 'species':
            from test_native_terastal_species import verify

            proof = verify(image, receipt['species'], receipt['species_compatibility'])
        else:
            from test_next90_terastal_type_lock import verify

            proof = verify(image)
        write_json(root / f'next90-{name}-{digest[:8]}.json', {
            'status': 'pass', 'rom_sha256': digest, **proof,
        })
        print(f'Next90 {name} passed', flush=True)


def verify_collection(rom, digest):
    from research_ue56_warp import Session
    from test_next42_kubfu_mgba import boot_flash
    from test_oinkologne_pc_mgba import BOX_SIZE, BOX_SLOTS, STORAGE_PTR

    save = (ROOT / 'next90-initial-collection.sav').read_bytes()
    published = json.loads((ROOT / f'next90-verification-{digest[:8]}.json').read_bytes())
    assert sha256(save).hexdigest() == published['collection_save_sha256']
    with TemporaryDirectory(prefix='next90-collection-') as folder:
        game = Session(rom, Path(folder))
        try:
            boot_flash(game, save[:0x20000])
            party = game.read(items.PARTY, 600)
            boxes = game.read(game.word(STORAGE_PTR) + 4, BOX_SIZE * BOX_SLOTS * 14)
            assert not any(party[items.BOX_FIELD::100]) and not any(boxes[items.BOX_FIELD::BOX_SIZE])
        finally:
            game.close()
    return {'sha256': sha256(save).hexdigest(), 'tera_fields_default_to_zero': True}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('replay', 'test'))
    parser.add_argument('--check', choices=CHECKS)
    args = parser.parse_args()
    {'replay': lambda: replay(ROOT),
     'test': lambda: run_tests(test, ROOT, ROM_NAME, args.check)}[args.action]()
