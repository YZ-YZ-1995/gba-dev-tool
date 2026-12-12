"""Build the V5.5.1 Mega ability update from the verified next96 delivery."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next95 import COLD_NAME, ROM_NAME, publish
from build_next96 import ROOT as PREVIOUS
from gba_tool.project import atomic_write


BASE = 'b4b1bb8b9b99f06b499b461b0e9fe1ca30ea211de688a96d8107031b78ffa15d'
ROOT = ARTIFACTS / 'ue56-next97-development'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'
VISUAL_CHECKS = ('ability-display', 'ability-summary')


def freeze():
    from gba_tool import native_premium_grade, native_trainer_integrity

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 717 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    changes = native_premium_grade.install(project)
    trainer_integrity = native_trainer_integrity.refresh_if_installed(project)
    image = project.rom.data
    save = (PREVIOUS / Path(ROM_NAME).with_suffix('.sav')).read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    assert len(project.rom.history) == 2
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next97-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED.name, image)
        atomic_write(stage / STAGED_SAVE.name, save)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(save).hexdigest(), 'transactions': len(metadata['history']),
            'mega_abilities': changes, 'trainer_integrity': trainer_integrity,
            'remaining': budget(project.rom),
        })
        stage.rename(ROOT)
    print('Next97 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next96_save_dex_count_mgba import verify as verify_continue
    from test_next97_battle_ability_text_mgba import verify as verify_summary
    from test_next97_mega_ability_display_mgba import verify as verify_display
    from test_next97_mega_abilities_mgba import verify as verify_mega

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    mega = verify_mega(rom, digest)
    continued = verify_continue(rom, digest, save_path)
    assert all(result['status'] == 'pass' and result['rom_sha256'] == digest for result in (mega, continued))
    write_json(root / f'next97-mega-abilities-{digest[:8]}.json', {**mega, 'continue_save_regression': continued})
    displays = (verify_display(rom, digest, root), verify_summary(rom, digest, root / f'battle-text-{digest[:8]}'))
    for check, result in zip(VISUAL_CHECKS, displays, strict=True):
        assert result['status'] == 'pass' and result['rom_sha256'] == digest
        write_json(root / f'next97-{check}-{digest[:8]}.json', result)
    print('Next97 Mega abilities, battle text and Continue screen mGBA checks passed', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name),
     'publish': lambda: publish(ROOT, version='next97', check='mega-abilities', baseline_sha256=BASE,
                                additional_checks=VISUAL_CHECKS)}[args.action]()
