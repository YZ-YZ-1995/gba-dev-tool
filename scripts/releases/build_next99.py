"""Restore the original 5.5 startup notice in the next98 release."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next95 import COLD_NAME, ROM_NAME, publish
from build_next98 import ROOT as PREVIOUS
from gba_tool.project import atomic_write


BASE = '9e1e4b211ff4d0187867c786c15ef48f1eab0d7c0dd5e81821d46baa93ba6c75'
ROOT = ARTIFACTS / 'ue56-next99-development'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'


def freeze():
    from gba_tool import native_startup_notice, native_trainer_integrity

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 722 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    notice = native_startup_notice.restore(project)
    integrity = native_trainer_integrity.refresh_if_installed(project)
    image = project.rom.data
    save = (PREVIOUS / Path(ROM_NAME).with_suffix('.sav')).read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    assert project.rom.history
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next99-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED.name, image)
        atomic_write(stage / STAGED_SAVE.name, save)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(save).hexdigest(), 'transactions': len(metadata['history']),
            'startup_notice': notice, 'trainer_integrity': integrity, 'remaining': budget(project.rom),
        })
        stage.rename(ROOT)
    print('Next99 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next99_startup_notice_mgba import verify

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    result = verify(rom, digest, save_path, screenshots=root / f'startup-{digest[:8]}')
    assert result['status'] == 'pass' and result['rom_sha256'] == digest
    write_json(root / f'next99-startup-notice-{digest[:8]}.json', result)
    print('Next99 original startup notice and handoff mGBA checks passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name),
     'publish': lambda: publish(ROOT, version='next99', check='startup-notice', baseline_sha256=BASE)}[args.action]()
