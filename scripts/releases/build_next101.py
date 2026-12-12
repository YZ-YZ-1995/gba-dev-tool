"""Build the Commander redraw fix from the verified next100 release."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next95 import COLD_NAME, ROM_NAME, publish
from build_next100 import ROOT as PREVIOUS
from gba_tool.project import atomic_write


BASE = 'ee5536fa500530c734523132203c5037e6d60861e43e7f6a908dddbf3efe8433'
ROOT = ARTIFACTS / 'ue56-next101-development'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'


def freeze():
    from gba_tool import native_commander, native_trainer_integrity

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 729 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    fix = native_commander.fix_sprite_redraw(project)
    integrity = native_trainer_integrity.refresh_if_installed(project)
    image = project.rom.data
    save = (PREVIOUS / Path(ROM_NAME).with_suffix('.sav')).read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    assert project.rom.history
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next101-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED.name, image)
        atomic_write(stage / STAGED_SAVE.name, save)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(save).hexdigest(), 'transactions': len(metadata['history']),
            'commander_redraw': fix, 'trainer_integrity': integrity, 'remaining': budget(project.rom),
        })
        stage.rename(ROOT)
    print('Next101 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next100_commander_visibility_mgba import verify as verify_visibility
    from test_next101_commander_redraw_mgba import verify as verify_redraw

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    screenshots = root / f'commander-redraw-{digest[:8]}'
    screenshots.mkdir(exist_ok=True)
    checks = {
        'redraw': verify_redraw(rom, digest, screenshots=screenshots),
        'visibility_regression': verify_visibility(rom, digest, screenshots=screenshots),
    }
    assert all(result['status'] == 'pass' and result['rom_sha256'] == digest for result in checks.values())
    write_json(root / f'next101-commander-redraw-{digest[:8]}.json',
               {'status': 'pass', 'rom_sha256': digest, **checks})
    print('Next101 Commander redraw and visibility mGBA checks passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name),
     'publish': lambda: publish(ROOT, version='next101', check='commander-redraw', baseline_sha256=BASE)}[args.action]()
