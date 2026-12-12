"""Build and package the three editions with the reviewed Champions changes."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from build_next103 import FULL_DEX_SAVE, SAVE_SHA, checked
from build_next107 import PROOF as PREVIOUS_PROOF, _check_destination, _check_note_links
from edition_release import EDITIONS, edition_filename, release_directory, release_fingerprints, stage_release, verified_stage
from release_tools import ARTIFACTS, ROOT


VERSION = 108
PROOF = 'champions-md-verification.json'


def verify(path, digest):
    from gba_tool import champions_md_battle_bond, champions_md_toxic_boost, champions_next108
    from test_champions_md_battle_bond import verify as verify_battle_bond
    from test_champions_md_commander import verify as verify_commander, verify_mgba as verify_commander_mgba
    from test_champions_md_learnsets import verify as verify_learnsets
    from test_crystal_followup_mgba import verify_independent
    from test_next108_toxic_boost import verify as verify_toxic_boost
    from test_public_description_layout import verify as verify_layout

    image = path.read_bytes()
    rules = champions_next108.verify(image)
    rules['toxic_boost_native'] = verify_toxic_boost(image)
    rules['commander_native'] = verify_commander(image)
    rules['commander_mgba'] = verify_commander_mgba(image)
    rules['battle_bond_native'] = verify_battle_bond(image)
    rules['reminder_native'] = verify_learnsets(image)
    descriptions = {feature.ABILITY: feature.DESCRIPTION
                    for feature in (champions_md_toxic_boost, champions_md_battle_bond)}
    rules['description_layout'] = verify_layout(path, digest, {'abilities': descriptions})
    return {**verify_independent(path, digest), 'champions_md': rules}


def stage():
    from gba_tool import champions_next108

    if not __debug__:
        raise RuntimeError('Run the release checks without -O so their assertions are active')
    verified_stage(VERSION - 1, PREVIOUS_PROOF)
    fingerprints = release_fingerprints(VERSION - 1, PREVIOUS_PROOF)
    stage_release(VERSION, PROOF, fingerprints, champions_next108.install, verify, 'champions_md')


def test():
    if not __debug__:
        raise RuntimeError('Run the release checks without -O so their assertions are active')
    fingerprints = release_fingerprints(VERSION, PROOF)
    root = release_directory(VERSION)
    with ProcessPoolExecutor(max_workers=len(EDITIONS)) as pool:
        runs = {edition: pool.submit(verify, root / edition_filename(filename, VERSION), fingerprints[edition])
                for edition, (_, filename) in EDITIONS.items()}
        for edition, run in runs.items():
            report = run.result()
            if report['status'] != 'pass' or report['rom_sha256'] != fingerprints[edition]:
                raise ValueError(f'{edition} did not pass mechanism verification')
            print(json.dumps({edition: report}, ensure_ascii=True), flush=True)


def package(destination):
    from verify_v551_sample_saves import verify as verify_sample_saves

    destination = Path(destination)
    _check_destination(destination)
    images = verified_stage(VERSION, PROOF)
    save = checked(release_directory(VERSION) / FULL_DEX_SAVE, SAVE_SHA)
    workbook = '究极绿宝石V5.5.1资料.xlsx'
    files = {
        workbook: checked(ARTIFACTS / '.game-public-workbook/public-item-descriptions.xlsx',
                          'd21492b9b618cd710f0108f1495f14dd5f506c2dff5c1e75ad7ceaefc39d4699'),
        '更新说明.md': (ROOT / 'docs/next108-delivery.md').read_bytes(),
    }
    for edition, (name, _) in EDITIONS.items():
        filename = Path(name.replace('（next103）', ''))
        files[filename.name] = images[edition]
        files[filename.with_suffix('.sav').name] = save

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / 'package'
        staged.mkdir()
        manifest = []
        for name, data in sorted(files.items()):
            path = staged / name
            path.write_bytes(data)
            digest = sha256(data).hexdigest()
            checked(path, digest)
            manifest.append(f'{digest}  {name}\n')
        (staged / 'SHA256SUMS.txt').write_bytes(''.join(manifest).encode('utf-8'))
        _check_note_links(staged, workbook)
        verify_sample_saves(staged, version=VERSION, proof_name=PROOF)
        _check_destination(destination)
        empty = destination.exists()
        if empty:
            destination.rmdir()  # Windows cannot rename onto an existing empty directory.
        try:
            staged.rename(destination)
        except OSError:
            if empty:
                destination.mkdir(exist_ok=True)
            raise
    print(f'Packaged next108 at {destination}', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ('stage', 'test'):
        commands.add_parser(action)
    commands.add_parser('package').add_argument('destination', type=Path)
    args = parser.parse_args()
    if args.action == 'package':
        package(args.destination)
    elif args.action == 'stage':
        stage()
    else:
        test()
