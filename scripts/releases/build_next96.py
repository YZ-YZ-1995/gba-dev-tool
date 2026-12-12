"""Build the V5.5.1 Continue screen repair from the verified next95 delivery."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next95 import COLD_NAME, ROM_NAME, ROOT as PREVIOUS, publish
from gba_tool.project import atomic_write


BASE = '0fd83056da8a1520b3a425ee72c75ee1bdbb120468ac5aed9ab6e8dc71aa2cc1'
ROOT = ARTIFACTS / 'ue56-next96-development'
FULL_SAVE = PREVIOUS / Path(ROM_NAME).with_suffix('.sav').name
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'


def freeze(full_save=FULL_SAVE):
    from gba_tool import native_save_dex_count

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 716 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    fix = native_save_dex_count.install(project)
    image, save = project.rom.data, full_save.read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next96-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED.name, image)
        atomic_write(stage / STAGED_SAVE.name, save)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(save).hexdigest(), 'transactions': len(metadata['history']),
            'continue_dex_count': fix, 'remaining': budget(project.rom),
        })
        stage.rename(ROOT)
    print('Next96 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next95_dex_counts_mgba import verify as verify_counts
    from test_next96_save_dex_count_mgba import verify as verify_continue

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    checks = {'continue': verify_continue(rom, digest, save_path, screenshot=root / 'continue-dex-1025.png'),
              'dex_overview': verify_counts(rom, digest, save_path)}
    assert all(result['status'] == 'pass' and result['rom_sha256'] == digest for result in checks.values())
    write_json(root / f'next96-continue-{digest[:8]}.json', {'status': 'pass', 'rom_sha256': digest, **checks})
    print('Next96 Continue screen mGBA checks passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    parser.add_argument('--full-save', type=Path, default=FULL_SAVE)
    args = parser.parse_args()
    {'freeze': lambda: freeze(args.full_save), 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name),
     'publish': lambda: publish(ROOT, version='next96', check='continue')}[args.action]()
