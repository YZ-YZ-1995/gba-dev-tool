"""Build and verify next91 from the published next90 project and collection."""

from argparse import ArgumentParser
from hashlib import sha256
import json

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next90 import ROOT as PREVIOUS, ROM_NAME as PREVIOUS_NAME
from gba_tool import native_trainer_integrity
from gba_tool.project import atomic_write


BASE = 'eb999a55eebaafff6dc0d5230d287729e37e3b61b53d2d33c71cb41db3db484d'
BASE_SAVE = '7b901e300324c4f1525e4209b2579d54d28c5a9a2d40521db800806cf5479f95'
ROOT = ARTIFACTS / 'ue56-next91-development'
ORIGINAL = PREVIOUS / PREVIOUS_NAME
ORIGINAL_SAVE = ORIGINAL.with_suffix('.sav')
ROM_NAME = '究极绿5.6-next91-星晶演出与收藏更新.gba'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'
COLD_NAME = 'cold-build.gba'
CHECKS = ('text', 'effects', 'stellar-form', 'collection', 'battle-regression')


def assemble(project):
    from gba_tool import native_terapagos_stellar_art, native_terastal_items, native_terastal_selection
    from gba_tool.native_ogerpon_summary_profile import install_terapagos_ability

    stellar = native_terapagos_stellar_art.install(project)
    effects = native_terastal_selection.install_next91_effects(project)
    text = native_terastal_items.install_next91_text(project)
    summary = install_terapagos_ability(project)
    checksum = native_trainer_integrity.refresh(project)
    return {'stellar_form': stellar, 'effects': effects, 'text': text, 'summary': summary,
            'trainer_checksum': checksum}


def freeze():
    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 699 and not metadata['future']
    project = load_fixture(ORIGINAL, BASE)
    changes = assemble(project)
    image = project.rom.data
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024
    metadata['free_space'] = project.free_space_evidence

    ROOT.mkdir(exist_ok=False)
    atomic_write(ROOT / 'project/base.gba', project.rom.source)
    atomic_write(STAGED, image)
    digest = write_journal(ROOT / 'project/project.json', metadata, project, image)
    write_json(ROOT / 'release-install.json', {
        'status': 'pass', 'baseline_sha256': BASE, 'sha256': digest, 'rom_filename': ROM_NAME,
        'transactions': len(metadata['history']), **changes, 'remaining': budget(project.rom),
    })
    print('Next91 candidate frozen', digest, flush=True)


def test(check=None, *, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(rom.read_bytes()).hexdigest() == digest
    for name in (check,) if check else CHECKS:
        if name == 'text':
            from test_next91_terastal_text_mgba import verify

            proof = verify(rom, digest)
        elif name == 'effects':
            from test_next91_terastal_effects_mgba import verify

            proof = verify(rom, digest)
        elif name == 'stellar-form':
            from test_next91_stellar_form_mgba import verify

            proof = verify(rom, digest)
        elif name == 'collection':
            from build_next91_collection_save import build

            assert sha256(ORIGINAL_SAVE.read_bytes()).hexdigest() == BASE_SAVE
            proof = build(rom, ORIGINAL_SAVE, save_path)
            assert proof['save_sha256'] == sha256(save_path.read_bytes()).hexdigest()
        else:
            from test_next90_terastal_battle_mgba import verify as verify_battle
            from test_next90_terastal_selection_mgba import verify as verify_priority

            proof = {'battle': verify_battle(rom, digest), 'priority': verify_priority(rom, digest)}
        write_json(root / f'next91-{name}-{digest[:8]}.json', {
            'status': 'pass', 'rom_sha256': digest, **proof,
        })
        print(f'Next91 {name} passed', flush=True)


def publish():
    receipt = json.loads((ROOT / 'release-install.json').read_bytes())
    digest, tag = receipt['sha256'], receipt['sha256'][:8]
    cold_name = f'cold-project-replay-{tag}.json'
    names = {name: f'next91-{name}-{tag}.json' for name in CHECKS}
    cold = json.loads((ROOT / cold_name).read_bytes())
    assert cold['sha256'] == digest and cold['status'] == 'pass'
    checks = {name: json.loads((ROOT / filename).read_bytes()) for name, filename in names.items()}
    assert all(proof['rom_sha256'] == digest and proof['status'] == 'pass' for proof in checks.values())
    staged, named = ROOT / COLD_NAME, ROOT / ROM_NAME
    staged_report, named_report = staged.with_suffix('.gba.build.json'), named.with_suffix('.gba.build.json')
    named_save = named.with_suffix('.sav')
    assert not any(path.exists() for path in (named, named_report, named_save))
    assert sha256(staged.read_bytes()).hexdigest() == digest
    save_digest = checks['collection']['save_sha256']
    assert sha256(STAGED_SAVE.read_bytes()).hexdigest() == save_digest
    assert sha256(ORIGINAL_SAVE.read_bytes()).hexdigest() == BASE_SAVE
    report = json.loads(staged_report.read_bytes())
    assert report['output_sha256'] == digest and report['transactions'] == receipt['transactions']
    write_json(ROOT / f'next91-verification-{tag}.json', {
        **cold, 'rom_filename': ROM_NAME, 'baseline_sha256': BASE,
        'collection_save_sha256': save_digest, 'collection_source_sha256': BASE_SAVE,
        'same_hash_reports': ['release-install.json', cold_name, *names.values()], 'gba_hardware_verified': False,
    })
    STAGED_SAVE.rename(named_save)
    staged_report.rename(named_report)
    staged.rename(named)
    print('Next91 verified', digest, flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    parser.add_argument('--check', choices=CHECKS)
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME),
     'test': lambda: run_tests(test, ROOT, ROM_NAME, args.check, generates_save=True), 'publish': publish}[args.action]()
