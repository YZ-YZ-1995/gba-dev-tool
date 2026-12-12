"""Build the next102 standard ROM and migrate the paired next101 saves."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, ROOT as WORKSPACE, budget, load_fixture, replay, write_journal, write_json
from build_next101 import ROOT as PREVIOUS, COLD_NAME, ROM_NAME
from next102_save import migrate
from gba_tool import native_next102_ability_names, native_next102_items, native_trainer_integrity
from gba_tool.project import atomic_write


BASE = '897a89c6bb29ed8fdca6c75d6e0f0c0cfc2a2fac89774c0b893de461ba8f3bc5'
ROOT = ARTIFACTS / 'ue56-next102-development'
SAVE_NAME = Path(ROM_NAME).with_suffix('.sav').name
PRIOR_DELIVERY = WORKSPACE / 'outputs/究极绿宝石V5.5.1交付'
DELIVERY = WORKSPACE / 'outputs/究极绿宝石V5.5.1-next102交付'
STANDARD_NAME = '究极绿宝石V5.5.1（next102）-标准版.gba'
MODIFIER_NAME = '究极绿宝石V5.5.1（next102）-含修改器.gba'
COLLECTION_SHA = 'ce0fbffca90a2ffca7dca0f604f21234fc1107723b4170135e171a34b7546f58'
FULL_DEX_SHA = 'a422ba9603147c3b45a3d4f560d9aac8c238491d98b7e422dd444c86a0f26cca'
STAGED = 'release-staging.gba'
STAGED_SAVE = 'collection-staging.sav'
FULL_DEX_SAVE = 'full-dex.sav'


def _migrate(path, expected):
    source = path.read_bytes()
    if sha256(source).hexdigest() != expected:
        raise ValueError(f'Unexpected next101 save: {path}')
    updated, report = migrate(source)
    if migrate(updated)[0] != updated:
        raise ValueError(f'Save migration is not idempotent: {path}')
    return updated, report


def freeze():
    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    base = metadata['working_sha256']
    assert base == BASE and len(metadata['history']) == 730 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, base)
    before = project.rom.data
    items = native_next102_items.install(project)
    abilities = native_next102_ability_names.install(project)
    integrity = native_trainer_integrity.refresh_if_installed(project)
    image = project.rom.data
    native_next102_ability_names.verify(before, image)
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024
    collection, collection_report = _migrate(PREVIOUS / SAVE_NAME, COLLECTION_SHA)
    full_dex, dex_report = _migrate(PRIOR_DELIVERY / SAVE_NAME, FULL_DEX_SHA)
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next102-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED, image)
        atomic_write(stage / STAGED_SAVE, collection)
        atomic_write(stage / FULL_DEX_SAVE, full_dex)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': base, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(collection).hexdigest(), 'full_dex_sha256': sha256(full_dex).hexdigest(),
            'transactions': len(metadata['history']), 'duplicate_items': items,
            'ability_names': abilities, 'trainer_integrity': integrity, 'remaining': budget(project.rom),
            'save_migration': {'collection': collection_report, 'full_dex': dex_report},
        })
        stage.rename(ROOT)
    print('Next102 candidate frozen', digest, flush=True)


def publish_standard():
    receipt = json.loads((ROOT / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    report = (ROOT / f'{COLD_NAME}.build.json').read_bytes()
    built = json.loads(report)
    previous_report, = PREVIOUS.glob('究极绿*.gba.build.json')
    previous = json.loads(previous_report.read_bytes())
    assert built['source_sha256'] == previous['source_sha256']
    assert built['output_sha256'] == digest and built['transactions'] == receipt['transactions']
    assert built['validation'] == previous['validation']
    assert not any(issue['severity'] == 'error' for issue in built['validation'])
    image = (ROOT / COLD_NAME).read_bytes()
    save = (ROOT / STAGED_SAVE).read_bytes()
    assert image == (ROOT / STAGED).read_bytes()
    assert sha256(image).hexdigest() == digest
    assert sha256(save).hexdigest() == receipt['save_sha256']
    for path, content in ((ROOT / f'{ROM_NAME}.build.json', report),
                          (ROOT / SAVE_NAME, save), (ROOT / ROM_NAME, image)):
        if path.exists():
            assert path.read_bytes() == content
        else:
            atomic_write(path, content)
    print('Next102 standard built', digest, flush=True)


def deliver():
    if DELIVERY.exists():
        raise FileExistsError(DELIVERY)
    receipt = json.loads((ROOT / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    standard_report = f'next102-standard-mgba-{digest[:8]}.json'
    modifier_report = 'next102-modifier-verification.json'
    standard, modifier = (json.loads((ROOT / name).read_bytes())
                          for name in (standard_report, modifier_report))
    assert standard['status'] == modifier['status'] == 'pass'
    assert standard['rom_sha256'] == modifier['baseline_rom_sha256'] == digest
    assert modifier['collection_save_sha256'] == receipt['save_sha256']
    dex_sha = receipt['full_dex_sha256']
    assert standard['saves']['full_dex']['migration']['save_sha256'] == modifier['full_dex_save_sha256'] == dex_sha
    standard_rom = (ROOT / ROM_NAME).read_bytes()
    modifier_rom = (ROOT / MODIFIER_NAME).read_bytes()
    full_dex = (ROOT / FULL_DEX_SAVE).read_bytes()
    files = {
        STANDARD_NAME: (standard_rom, digest),
        MODIFIER_NAME: (modifier_rom, modifier['rom_sha256']),
        Path(STANDARD_NAME).with_suffix('.sav').name: (full_dex, dex_sha),
        Path(MODIFIER_NAME).with_suffix('.sav').name: (full_dex, dex_sha),
    }
    with TemporaryDirectory(dir=DELIVERY.parent, prefix='next102-delivery-') as directory:
        stage = Path(directory)
        for name, (content, expected) in files.items():
            assert sha256(content).hexdigest() == expected
            atomic_write(stage / name, content)
            assert sha256((stage / name).read_bytes()).hexdigest() == expected
        atomic_write(stage / '更新说明.md', (WORKSPACE / 'docs/next102-delivery.md').read_bytes())
        stage.rename(DELIVERY)
    write_json(ROOT / f'next102-verification-{digest[:8]}.json', {
        'status': 'pass', 'baseline_sha256': BASE, 'transactions': receipt['transactions'],
        'delivery': {name: expected for name, (_, expected) in files.items()},
        'reports': [f'{ROM_NAME}.build.json', standard_report, modifier_report],
    })
    print('Next102 standard and modifier delivered', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'publish-standard', 'deliver'))
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME),
     'publish-standard': publish_standard, 'deliver': deliver}[args.action]()
