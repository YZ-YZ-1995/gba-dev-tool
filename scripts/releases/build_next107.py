"""Build the three editions with the reviewed catalog wording."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from build_next103 import FULL_DEX_SAVE, SAVE_SHA, checked
from build_next106 import PROOF as PREVIOUS_PROOF
from edition_release import (
    EDITIONS, ROM_NAME, deliver_release, edition_filename, release_directory,
    release_fingerprints, stage_release, verified_stage,
)
from release_tools import ARTIFACTS, ROOT, load_fixture, write_json
from gba_tool import public_descriptions
from gba_tool.native_trainer_integrity import refresh
from gba_tool.official_rules import transaction_fingerprint
from gba_tool.rom import RomImage


VERSION = 107
PROOF = 'catalog-wording-verification.json'
LAYOUT = 'catalog-layout-verification.json'


def fingerprints():
    verified_stage(VERSION - 1, PREVIOUS_PROOF)
    return release_fingerprints(VERSION - 1, PREVIOUS_PROOF)


def install(project):
    rows = public_descriptions.install(project)
    return {'counts': {kind: len(group) for kind, group in rows.items()},
            'trainer_integrity': refresh(project)}


def review():
    project = load_fixture(release_directory(VERSION - 1) / ROM_NAME, fingerprints()['standard'])
    print(json.dumps(install(project), ensure_ascii=False), flush=True)
    corrections, = (entry for entry in project.rom.history if entry.label == public_descriptions.LABEL)
    print(transaction_fingerprint(corrections), sha256(project.rom.data).hexdigest(), flush=True)


def verify(path, digest):
    from test_crystal_followup_mgba import verify_independent
    from test_official_cud_chew import verify as verify_cud_chew
    from test_official_moves import verify as verify_moves

    image = path.read_bytes()
    rows = public_descriptions.verify(RomImage(image))
    mechanics = {'cud_chew': verify_cud_chew(image), 'moves': verify_moves(image, wording=False)}
    report = verify_independent(path, digest)
    return {**report, 'localized': {kind: len(group) for kind, group in rows.items()}, 'mechanics': mechanics}


def test():
    if not __debug__:
        raise RuntimeError('Run the release checks without -O so their assertions are active')
    root = release_directory(VERSION)
    editions = json.loads((root / PROOF).read_bytes())['editions']
    with ProcessPoolExecutor(max_workers=len(EDITIONS)) as pool:
        runs = {}
        for edition, (_, filename) in EDITIONS.items():
            digest = editions[edition]['rom_sha256']
            path = root / edition_filename(filename, VERSION)
            checked(path, digest)
            runs[edition] = pool.submit(verify, path, digest)
        for edition, run in runs.items():
            report = run.result()
            if report['status'] != 'pass' or report['rom_sha256'] != editions[edition]['rom_sha256']:
                raise ValueError(f'{edition} did not pass mechanism verification')
            print(json.dumps({edition: report}, ensure_ascii=True), flush=True)


def checked_layout():
    root = release_directory(VERSION)
    report = json.loads((root / LAYOUT).read_bytes())
    proof = json.loads((root / PROOF).read_bytes())
    if report['status'] != 'pass' or report['rom_sha256'] != proof['editions']['standard']['rom_sha256']:
        raise ValueError('The final ROM has not passed the wording layout checks')
    words = public_descriptions.verify(RomImage.from_file(root / ROM_NAME))
    for kind, group in words.items():
        distinct = {}
        for ident, text in group.items():
            distinct.setdefault(text, str(ident))
        if set(report[kind]) != set(distinct.values()):
            raise ValueError(f'The {kind} display check is missing reviewed text')


def stage():
    stage_release(VERSION, PROOF, fingerprints(), install, verify, 'catalog_wording')


def layout():
    from test_public_description_layout import verify as verify_layout

    root = release_directory(VERSION)
    image = root / ROM_NAME
    if not (root / LAYOUT).exists():
        payload = image.read_bytes()
        words = public_descriptions.verify(RomImage(payload))
        proof = json.loads((root / PROOF).read_bytes())
        report = verify_layout(image, proof['editions']['standard']['rom_sha256'], words)
        write_json(root / LAYOUT, report)
    checked_layout()


def deliver():
    checked_layout()
    deliver_release(VERSION, PROOF, fingerprints())


def _check_destination(destination):
    if Path(os.path.abspath(destination)) != destination.resolve() or (destination.exists() and (
            not destination.is_dir() or any(destination.iterdir()))):
        raise FileExistsError(f'Choose a new or empty release directory without linked paths: {destination}')


def _check_note_links(stage, workbook):
    stage = stage.resolve()
    notes = (stage / '更新说明.md').read_text(encoding='utf-8')
    # The release notes use Markdown inline links and reference definitions.
    destinations = re.findall(
        r'(?:\]\(\s*|^ {0,3}\[[^\]\n]+\]:[ \t]*)'
        r'(?:<([^>\n]+)>|((?:[^()\s]|\([^()\s]*\))+))', notes, re.MULTILINE)
    local_files = set()
    for enclosed, bare in destinations:
        target = enclosed or bare
        url = urlsplit(target)
        if url.scheme in ('http', 'https', 'ftp', 'mailto') or target.startswith('//'):
            continue
        if not url.path and not url.scheme:
            continue
        relative = Path(unquote(url.path))
        file = (stage / relative).resolve()
        if url.scheme or relative.anchor or not file.is_relative_to(stage) or not file.is_file():
            raise ValueError(f'Release notes link outside the package or to a missing file: {target}')
        local_files.add(file)
    if stage / workbook not in local_files:
        raise ValueError('Release notes must link to the bundled workbook')


def package(destination):
    destination = Path(destination)
    _check_destination(destination)
    checked_layout()
    images = verified_stage(VERSION, PROOF)
    save = checked(release_directory(VERSION) / FULL_DEX_SAVE, SAVE_SHA)
    workbook = '究极绿宝石V5.5.1资料.xlsx'
    files = {
        workbook: checked(ARTIFACTS / '.game-public-workbook/public-item-descriptions.xlsx',
                          'd21492b9b618cd710f0108f1495f14dd5f506c2dff5c1e75ad7ceaefc39d4699'),
        '更新说明.md': (ROOT / 'docs/next107-delivery.md').read_bytes(),
    }
    for edition, (name, _) in EDITIONS.items():
        filename = Path(name.replace('（next103）', ''))
        files[filename.name] = images[edition]
        files[filename.with_suffix('.sav').name] = save

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        stage = Path(directory) / 'package'
        stage.mkdir()
        checksums = []
        for name, data in sorted(files.items()):
            (stage / name).write_bytes(data)
            digest = sha256(data).hexdigest()
            checked(stage / name, digest)
            checksums.append(f'{digest}  {name}\n')
        (stage / 'SHA256SUMS.txt').write_bytes(''.join(checksums).encode('utf-8'))
        _check_note_links(stage, workbook)
        _check_destination(destination)
        was_empty_directory = destination.exists()
        if was_empty_directory:
            destination.rmdir()  # Windows cannot rename onto an existing empty directory.
        try:
            stage.rename(destination)
        except OSError:
            if was_empty_directory:
                destination.mkdir(exist_ok=True)
            raise
    print(f'Packaged next107 at {destination}', flush=True)


if __name__ == '__main__':
    actions = {'review': review, 'stage': stage, 'layout': layout, 'deliver': deliver, 'test': test}
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for action in actions:
        commands.add_parser(action)
    commands.add_parser('package').add_argument('destination', type=Path)
    args = parser.parse_args()
    if args.action == 'package':
        package(args.destination)
    else:
        actions[args.action]()
