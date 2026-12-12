"""Build the V5.5.1 Pokédex display repair from the verified next94 delivery."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next94 import ROM_NAME, ROOT as PREVIOUS
from gba_tool import native_dex_list_display, native_dex_overview_counts
from gba_tool.project import atomic_write


BASE = 'b148e899ca4055e26fb9dc9c8bc7ba3080342ae61d9a89a1c7454d719373ca99'
ROOT = ARTIFACTS / 'ue56-next95-development'
FULL_SAVE = ARTIFACTS / 'ue56-next96-development' / Path(ROM_NAME).with_suffix('.sav').name
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'
COLD_NAME = 'cold-build.gba'


def freeze(full_save=FULL_SAVE):
    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 714 and not metadata['future']
    project = load_fixture(PREVIOUS / ROM_NAME, BASE)
    fixes = {'list': native_dex_list_display.install(project), 'counts': native_dex_overview_counts.install(project)}
    image, save = project.rom.data, full_save.read_bytes()
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024 and len(save) == 0x20010
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next95-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', project.rom.source)
        atomic_write(stage / STAGED.name, image)
        atomic_write(stage / STAGED_SAVE.name, save)
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE, 'rom_filename': ROM_NAME,
            'save_sha256': sha256(save).hexdigest(), 'transactions': len(metadata['history']),
            'fixes': fixes, 'remaining': budget(project.rom),
        })
        stage.rename(ROOT)
    print('Next95 candidate frozen', digest, flush=True)


def test(*, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    from test_next95_dex_counts_mgba import verify as verify_counts
    from test_next95_dex_list_mgba import verify as verify_list

    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(save_path.read_bytes()).hexdigest() == receipt['save_sha256']
    checks = {'list': verify_list(rom, digest, save_path, screenshots=root),
              'counts': verify_counts(rom, digest, save_path)}
    assert all(result['status'] == 'pass' and result['rom_sha256'] == digest for result in checks.values())
    write_json(root / f'next95-dex-{digest[:8]}.json', {'status': 'pass', 'rom_sha256': digest, **checks})
    print('Next95 Pokédex mGBA checks passed', flush=True)


def publish(root=ROOT, *, version='next95', check='dex', baseline_sha256=BASE, additional_checks=()):
    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    cold_name, test_name = f'cold-project-replay-{digest[:8]}.json', f'{version}-{check}-{digest[:8]}.json'
    cold, proof = [json.loads((root / name).read_bytes()) for name in (cold_name, test_name)]
    assert cold['status'] == proof['status'] == 'pass' and cold['sha256'] == proof['rom_sha256'] == digest
    extra_names = [f'{version}-{name}-{digest[:8]}.json' for name in additional_checks]
    for name in extra_names:
        proof = json.loads((root / name).read_bytes())
        assert proof['status'] == 'pass' and proof['rom_sha256'] == digest
    staged, named = root / COLD_NAME, root / ROM_NAME
    image, save = staged.read_bytes(), (root / STAGED_SAVE.name).read_bytes()
    report = staged.with_suffix('.gba.build.json').read_bytes()
    assert sha256(image).hexdigest() == json.loads(report)['output_sha256'] == digest
    assert sha256(save).hexdigest() == receipt['save_sha256']
    report_name = root / f'{version}-verification-{digest[:8]}.json'
    summary = {**cold, 'rom_filename': ROM_NAME, 'baseline_sha256': baseline_sha256,
               'collection_save_sha256': receipt['save_sha256'],
               'same_hash_reports': ['release-install.json', cold_name, test_name, *extra_names],
               'gba_hardware_verified': False}
    if report_name.exists():
        assert json.loads(report_name.read_bytes()) == summary
    else:
        write_json(report_name, summary)
    for path, data in ((named.with_suffix('.sav'), save), (named.with_suffix('.gba.build.json'), report), (named, image)):
        if path.exists():
            assert path.read_bytes() == data
        else:
            atomic_write(path, data)
    print(f'{version.capitalize()} verified', digest, flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    parser.add_argument('--full-save', type=Path, default=FULL_SAVE)
    args = parser.parse_args()
    {'freeze': lambda: freeze(args.full_save), 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME), 'test': lambda: run_tests(test, ROOT, ROM_NAME, save_name=Path(ROM_NAME).with_suffix('.sav').name), 'publish': publish}[args.action]()
