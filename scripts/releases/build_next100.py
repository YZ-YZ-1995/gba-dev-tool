"""Build the V5.5.1 battle flow fixes from next99."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next95 import COLD_NAME, ROM_NAME, publish
from build_next99 import ROOT as PREVIOUS
from gba_tool.project import atomic_write


BASE = 'f7015e80ae6bfab02fd1c68a7e4c05586ded76e8a254da398cdf6f64ed72870a'
ROOT = ARTIFACTS / 'ue56-next100-development'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'


def freeze():
    from gba_tool import native_commander, native_dynamax_power, native_startup_notice
    from gba_tool import native_syrup_bomb, native_trainer_integrity

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 724 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    fixes = {
        'startup_notice_repack': native_startup_notice.repack_fragments(project),
        'dynamax_duration': native_syrup_bomb.repair_dynamax_duration(project),
        'commander_visibility': native_commander.fix_visibility(project),
        'dynamax_power': native_dynamax_power.install(project),
    }
    integrity = native_trainer_integrity.refresh_if_installed(project)
    image = project.rom.data
    save = (PREVIOUS / Path(ROM_NAME).with_suffix('.sav')).read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    assert project.rom.history
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next100-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED.name, image)
        atomic_write(stage / STAGED_SAVE.name, save)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(save).hexdigest(), 'transactions': len(metadata['history']),
            'fixes': fixes, 'trainer_integrity': integrity, 'remaining': budget(project.rom),
        })
        stage.rename(ROOT)
    print('Next100 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next99_startup_notice_mgba import verify as verify_startup
    from test_next100_commander_visibility_mgba import verify as verify_visibility
    from test_next100_dynamax_duration_mgba import verify as verify_duration
    from test_next100_dondozo_damage_mgba import verify as verify_damage

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    screenshots = root / f'battle-fixes-{digest[:8]}'
    screenshots.mkdir(exist_ok=True)
    checks = {
        'dynamax_duration': verify_duration(rom, digest, screenshots=screenshots),
        'commander_visibility': verify_visibility(rom, digest, screenshots=screenshots),
        'dondozo_damage': verify_damage(rom, digest),
        'startup_regression': verify_startup(rom, digest, save_path),
    }
    assert all(result['status'] == 'pass' and result['rom_sha256'] == digest for result in checks.values())
    write_json(root / f'next100-battle-fixes-{digest[:8]}.json', {'status': 'pass', 'rom_sha256': digest, **checks})
    print('Next100 battle fixes and startup regression mGBA checks passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name),
     'publish': lambda: publish(ROOT, version='next100', check='battle-fixes', baseline_sha256=BASE)}[args.action]()
