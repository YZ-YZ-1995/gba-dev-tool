"""Build next93 from the verified next92 ROM and the current same-name save."""

from argparse import ArgumentParser
from hashlib import sha256
import json

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next92 import ROOT as PREVIOUS, ROM_NAME as PREVIOUS_NAME
from gba_tool.project import atomic_write


BASE = 'bac04d8bc4b731fe1fc0e9289bc387dbfc7f03b171ef48609029a8f8e0c9f015'
ROOT = ARTIFACTS / 'ue56-next93-development'
ORIGINAL = PREVIOUS / PREVIOUS_NAME
SOURCE_SAVE = ORIGINAL.with_suffix('.sav')
ROM_NAME = '究极绿5.6-next93-太晶演出与形态修复.gba'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'
COLD_NAME = 'cold-build.gba'
CHECKS = ('berries', 'crystal', 'forms', 'color-change', 'battle-regression', 'bag-regression', 'save')


def assemble(project):
    from gba_tool import native_bag_quantity, native_berry_tags, native_ogerpon_mask_summary, native_terastal_mask
    from gba_tool import native_terastal_selection, native_terastal_type_lock, native_trainer_integrity

    changes = {
        'berry_tags': native_berry_tags.install(project),
        'berries': native_bag_quantity.install_berry_numbers(project),
        'crystal_effects': native_terastal_selection.install_next93_effects(project),
        'crystal_sheen': native_terastal_mask.install_next93(project),
        'forms': native_ogerpon_mask_summary.install_battle_forms(project),
        'color_change': native_terastal_type_lock.install_next93_color_change(project),
    }
    changes['trainer_checksum'] = native_trainer_integrity.refresh(project)
    return changes


def freeze():
    if STAGED.exists() or (ROOT / 'project/project.json').exists():
        raise FileExistsError(STAGED)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 707 and not metadata['future']
    project = load_fixture(ORIGINAL, BASE)
    changes = assemble(project)
    image = project.rom.data
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024
    source_save = SOURCE_SAVE.read_bytes()
    assert len(source_save) == 0x20010
    metadata['free_space'] = project.free_space_evidence

    ROOT.mkdir(exist_ok=True)
    atomic_write(ROOT / 'project/base.gba', project.rom.source)
    atomic_write(STAGED, image)
    digest = write_journal(ROOT / 'project/project.json', metadata, project, image)
    write_json(ROOT / 'release-install.json', {
        'status': 'pass', 'baseline_sha256': BASE, 'sha256': digest, 'rom_filename': ROM_NAME,
        'source_save_sha256': sha256(source_save).hexdigest(), 'transactions': len(metadata['history']),
        **changes, 'remaining': budget(project.rom),
    })
    print('Next93 candidate frozen', digest, flush=True)


def test(check=None, *, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(rom.read_bytes()).hexdigest() == digest
    for name in (check,) if check else CHECKS:
        if name == 'berries':
            from test_next93_berry_numbers_mgba import verify
            from test_next93_berry_tags_mgba import verify as verify_tags

            proof = {'rows': verify(rom, digest, ORIGINAL), 'tags': verify_tags(rom, digest)}
        elif name == 'crystal':
            from test_next93_terastal_effects_mgba import verify
            from test_next92_terastal_mask_mgba import verify as verify_sheen

            proof = {'activation': verify(rom, digest, screenshot=root / 'next93-crystal-preview.png'),
                     'sustained': verify_sheen(rom, digest, screenshot=root / 'next93-crystal-sheen.png', soft=True)}
        elif name == 'forms':
            from test_next91_stellar_form_mgba import verify as verify_stellar
            from test_next93_battle_summary_mgba import verify

            proof = {'mega_and_palafin': verify(rom, digest),
                     'terapagos': verify_stellar(rom, digest, summary_art=True)}
        elif name == 'color-change':
            from test_next93_color_change_mgba import verify

            proof = verify(rom, digest)
        elif name == 'battle-regression':
            from test_next90_terastal_battle_mgba import verify as verify_battle
            from test_next90_terastal_selection_mgba import verify as verify_priority

            proof = {'battle': verify_battle(rom, digest), 'priority': verify_priority(rom, digest)}
        elif name == 'bag-regression':
            from test_next92_bag_quantity_mgba import verify as verify_quantity
            from test_next92_orb_mgba import verify as verify_orb
            from test_next92_terastal_icons_mgba import verify as verify_icons

            proof = {'quantity': verify_quantity(rom, digest), 'orb': verify_orb(rom, digest),
                     'icons': verify_icons(rom, digest)}
        else:
            from build_next93_test_save import build

            assert sha256(SOURCE_SAVE.read_bytes()).hexdigest() == receipt['source_save_sha256']
            proof = build(rom, SOURCE_SAVE, save_path)
        write_json(root / f'next93-{name}-{digest[:8]}.json', {'status': 'pass', **proof, 'rom_sha256': digest})
        print(f'Next93 {name} passed', flush=True)


def publish():
    receipt = json.loads((ROOT / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    tag = digest[:8]
    cold_name = f'cold-project-replay-{tag}.json'
    check_names = {name: f'next93-{name}-{tag}.json' for name in CHECKS}
    cold = json.loads((ROOT / cold_name).read_bytes())
    checks = {name: json.loads((ROOT / filename).read_bytes()) for name, filename in check_names.items()}
    assert cold['sha256'] == digest and cold['status'] == 'pass'
    assert all(proof['rom_sha256'] == digest and proof['status'] == 'pass' for proof in checks.values())
    staged, named = ROOT / COLD_NAME, ROOT / ROM_NAME
    staged_report, named_report = staged.with_suffix('.gba.build.json'), named.with_suffix('.gba.build.json')
    named_save = named.with_suffix('.sav')
    assert not any(path.exists() for path in (named, named_report, named_save))
    assert sha256(staged.read_bytes()).hexdigest() == digest
    save_digest = sha256(STAGED_SAVE.read_bytes()).hexdigest()
    assert save_digest == checks['save']['save_sha256']
    report = json.loads(staged_report.read_bytes())
    assert report['output_sha256'] == digest and report['transactions'] == receipt['transactions']
    atomic_write(named, staged.read_bytes())
    atomic_write(named_report, staged_report.read_bytes())
    atomic_write(named_save, STAGED_SAVE.read_bytes())
    write_json(ROOT / f'next93-verification-{tag}.json', {
        **cold, 'rom_filename': ROM_NAME, 'baseline_sha256': BASE,
        'collection_save_sha256': save_digest, 'collection_source_sha256': receipt['source_save_sha256'],
        'same_hash_reports': ['release-install.json', cold_name, *check_names.values()],
        'gba_hardware_verified': False,
    })
    print('Next93 verified', digest, flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    parser.add_argument('--check', choices=CHECKS)
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME),
     'test': lambda: run_tests(test, ROOT, ROM_NAME, args.check, generates_save=True), 'publish': publish}[args.action]()
