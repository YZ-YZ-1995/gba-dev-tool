"""Build the V5.5.1 save and battle display repairs from next97."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next95 import COLD_NAME, ROM_NAME, publish
from build_next97 import ROOT as PREVIOUS
from gba_tool.project import atomic_write


BASE = 'cec96d84da3a082669e07d6ecf73bb96c0272fc47474ad64b4e57253241d067a'
ROOT = ARTIFACTS / 'ue56-next98-development'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'


def freeze():
    from gba_tool import native_hp_display, native_ogerpon_summary_profile, native_save_dex_count, native_trainer_integrity

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 719 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    fixes = {
        'save_count': native_save_dex_count.install_save_summary(project),
        'hp_display': native_hp_display.install(project),
        'battle_party_abilities': native_ogerpon_summary_profile.install_battle_party_abilities(project),
    }
    integrity = native_trainer_integrity.refresh_if_installed(project)
    image = project.rom.data
    save = (PREVIOUS / Path(ROM_NAME).with_suffix('.sav')).read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    assert project.rom.history
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next98-freeze-') as directory:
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
    print('Next98 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next98_battle_summary_abilities_mgba import verify as verify_party
    from test_next98_hp_display_mgba import verify as verify_hp
    from test_next98_save_count_mgba import verify as verify_save

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    screenshots = root / f'display-{digest[:8]}'
    screenshots.mkdir(exist_ok=True)
    checks = {
        'save_count': verify_save(rom, digest, save_path, screenshots=screenshots),
        'hp_display': verify_hp(rom, digest, screenshots=screenshots),
        'battle_party_abilities': verify_party(rom, digest, screenshots=screenshots),
    }
    assert all(result['status'] == 'pass' and result['rom_sha256'] == digest for result in checks.values())
    write_json(root / f'next98-display-{digest[:8]}.json', {'status': 'pass', 'rom_sha256': digest, **checks})
    print('Next98 save and battle display mGBA checks passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name),
     'publish': lambda: publish(ROOT, version='next98', check='display', baseline_sha256=BASE)}[args.action]()
