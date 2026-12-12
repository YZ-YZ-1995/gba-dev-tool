"""Build next94 from the verified next93 ROM and copy its current save."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next93 import ROOT as PREVIOUS, ROM_NAME as PREVIOUS_NAME
from gba_tool import native_berry_tags
from gba_tool.project import atomic_write


BASE = '9c74690fc399b5e10fd9b78a3d2689b40f00c7424a1803e9042caae20f0dc472'
ROOT = ARTIFACTS / 'ue56-next94-development'
ORIGINAL = PREVIOUS / PREVIOUS_NAME
ROM_NAME = '究极绿宝石V5.5.1.gba'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'
COLD_NAME = 'cold-build.gba'
CHECKS = ('berry-tags', 'berry-numbers', 'battle', 'save')


def freeze():
    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 713 and not metadata['future']
    project = load_fixture(ORIGINAL, BASE)
    changes = native_berry_tags.install_next94(project)
    image = project.rom.data
    source_save = ORIGINAL.with_suffix('.sav').read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024
    assert len(source_save) == 0x20010

    with TemporaryDirectory(prefix='next94-freeze-', dir=ARTIFACTS) as directory:
        staging = Path(directory)
        atomic_write(staging / 'project/base.gba', project.rom.source)
        atomic_write(staging / STAGED.name, image)
        atomic_write(staging / STAGED_SAVE.name, source_save)
        digest = write_journal(staging / 'project/project.json', metadata, project, image)
        write_json(staging / 'release-install.json', {
            'status': 'pass', 'baseline_sha256': BASE, 'sha256': digest, 'rom_filename': ROM_NAME,
            'source_save_sha256': sha256(source_save).hexdigest(), 'transactions': len(metadata['history']),
            'berry_tags': changes, 'remaining': budget(project.rom),
        })
        staging.rename(ROOT)
    print('Next94 candidate frozen', digest, flush=True)


def verify_save(expected, *, candidate=STAGED, save_path=STAGED_SAVE):
    from research_ue56_warp import Session
    from test_next42_kubfu_mgba import boot_flash
    from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes, snapshot

    save = save_path.read_bytes()
    assert sha256(save).hexdigest() == expected
    states = []
    with TemporaryDirectory(prefix='next94-save-') as directory:
        for rom in (ORIGINAL, candidate):
            game = Session(rom, Path(directory))
            try:
                boot_flash(game, save[:FLASH_SIZE])
                assert flash_bytes(game) == save[:FLASH_SIZE]
                states.append(snapshot(game))
            finally:
                game.close()
    assert states[0] == states[1]
    return {'save_sha256': expected, 'byte_identical_copy': True, 'cold_flash_reload': True,
            'party_storage_position_and_inventory_match': True}


def test(check=None, *, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(rom.read_bytes()).hexdigest() == digest
    for name in (check,) if check else CHECKS:
        if name == 'berry-tags':
            from test_next94_berry_tags_mgba import verify

            proof = verify(rom, digest, ORIGINAL)
        elif name == 'berry-numbers':
            from build_next92 import ROOT as NEXT92, ROM_NAME as NEXT92_NAME
            from test_next93_berry_numbers_mgba import verify

            proof = verify(rom, digest, NEXT92 / NEXT92_NAME)
        elif name == 'battle':
            from test_next90_terastal_battle_mgba import verify

            proof = verify(rom, digest)
        else:
            proof = verify_save(receipt['source_save_sha256'], candidate=rom, save_path=save_path)
        assert proof.get('status', 'pass') == 'pass' and proof.get('rom_sha256', digest) == digest
        write_json(root / f'next94-{name}-{digest[:8]}.json', {**proof, 'status': 'pass', 'rom_sha256': digest})
        print(f'Next94 {name} passed', flush=True)


def publish():
    receipt = json.loads((ROOT / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    cold_name = f'cold-project-replay-{digest[:8]}.json'
    names = {name: f'next94-{name}-{digest[:8]}.json' for name in CHECKS}
    cold = json.loads((ROOT / cold_name).read_bytes())
    checks = {name: json.loads((ROOT / filename).read_bytes()) for name, filename in names.items()}
    assert cold['sha256'] == digest and cold['status'] == 'pass'
    assert all(proof['rom_sha256'] == digest and proof['status'] == 'pass' for proof in checks.values())
    staged, named = ROOT / COLD_NAME, ROOT / ROM_NAME
    if named.exists():
        raise FileExistsError(named)
    report, save, image = staged.with_suffix('.gba.build.json').read_bytes(), STAGED_SAVE.read_bytes(), staged.read_bytes()
    build = json.loads(report)
    assert sha256(image).hexdigest() == build['output_sha256'] == digest
    assert build['transactions'] == receipt['transactions']
    save_digest = sha256(save).hexdigest()
    assert save_digest == checks['save']['save_sha256'] == receipt['source_save_sha256']
    verification = ROOT / f'next94-verification-{digest[:8]}.json'
    result = {**cold, 'rom_filename': ROM_NAME, 'baseline_sha256': BASE, 'collection_save_sha256': save_digest,
              'same_hash_reports': ['release-install.json', cold_name, *names.values()], 'gba_hardware_verified': False}
    if verification.exists():
        assert json.loads(verification.read_bytes()) == result
    else:
        write_json(verification, result)
    for path, data in ((named.with_suffix('.sav'), save), (named.with_suffix('.gba.build.json'), report), (named, image)):
        if path.exists() and path != named:
            assert path.read_bytes() == data
        else:
            atomic_write(path, data)
    print('Next94 verified', digest, flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    parser.add_argument('--check', choices=CHECKS)
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME),
     'test': lambda: run_tests(test, ROOT, ROM_NAME, args.check, save_name=Path(ROM_NAME).with_suffix('.sav').name), 'publish': publish}[args.action]()
