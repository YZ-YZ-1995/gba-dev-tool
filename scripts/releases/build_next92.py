"""Build next92 and migrate a copy of its next91 collection save."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from release_tools import ARTIFACTS, budget, load_fixture, replay, run_tests, write_journal, write_json
from build_next91 import ROOT as PREVIOUS, ROM_NAME as PREVIOUS_NAME
from gba_tool import native_trainer_integrity
from gba_tool.project import atomic_write


BASE = '90139402cf83b302e5d35275993a858b341056a202a7195f3a498ed58f7627a9'
ROOT = ARTIFACTS / 'ue56-next92-development'
ORIGINAL = PREVIOUS / PREVIOUS_NAME
ORIGINAL_SAVE = ORIGINAL.with_suffix('.sav')
ROM_NAME = '究极绿5.6-next92-背包数量与太晶外观.gba'
STAGED = ROOT / 'release-staging.gba'
STAGED_SAVE = ROOT / 'collection-staging.sav'
COLD_NAME = 'cold-build.gba'
CHECKS = ('quantity', 'orb', 'icons', 'mask', 'collection', 'battle-regression')


def assemble(project):
    from gba_tool import native_bag_quantity, native_next92_space, native_terastal_items
    from gba_tool import native_terastal_mask, native_terastal_selection

    space = native_next92_space.approve(project)
    quantity = native_bag_quantity.install(project)
    orb = native_terastal_items.install_next92_orb(project)
    icons = native_terastal_selection.install_next92_icons(project)
    mask = native_terastal_mask.install(project)
    checksum = native_trainer_integrity.refresh(project)
    return {'space': space, 'quantity': quantity, 'orb': orb, 'icons': icons,
            'mask': mask, 'trainer_checksum': checksum}


def freeze():
    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    assert metadata['working_sha256'] == BASE and len(metadata['history']) == 703 and not metadata['future']
    project = load_fixture(ORIGINAL, BASE)
    changes = assemble(project)
    image = project.rom.data
    assert len(image) == len(project.rom.source) == 32 * 1024 * 1024
    metadata['free_space'] = project.free_space_evidence

    ROOT.mkdir(exist_ok=False)
    atomic_write(ROOT / 'project/base.gba', project.rom.source)
    atomic_write(STAGED, image)
    digest = write_journal(ROOT / 'project/project.json', metadata, project, image)
    save_source = ORIGINAL_SAVE.read_bytes()
    assert len(save_source) == 0x20010
    write_json(ROOT / 'release-install.json', {
        'status': 'pass', 'baseline_sha256': BASE, 'sha256': digest, 'rom_filename': ROM_NAME,
        'source_save_sha256': sha256(save_source).hexdigest(), 'transactions': len(metadata['history']),
        **changes, 'remaining': budget(project.rom),
    })
    print('Next92 candidate frozen', digest, flush=True)


def collection_save(source_digest, *, rom=STAGED, save_path=STAGED_SAVE):
    from add_next86_collection_bag import PC_POCKET, RANGES, snapshot as bag_snapshot
    from build_next81_box_save import open_save
    from build_next86_collection_save import snapshot as save_snapshot
    from gba_tool.native_terastal_items import ORB, STELLAR_SHARD
    from probe_item_compaction_save import SAVE, encode_slots, rows_at
    from research_ue56_warp import Session
    import research_ue56_save_stream as native
    from test_next42_kubfu_mgba import boot_flash
    from test_next86_roster_save_mgba import FLASH_SIZE, flash_bytes, latest_complete, snapshot, verify_bag_screens

    source = ORIGINAL_SAVE.read_bytes()
    assert len(source) == FLASH_SIZE + 16 and sha256(source).hexdigest() == source_digest
    native.ROM = ORIGINAL.read_bytes()
    old = open_save(source)
    original_state = save_snapshot(old)
    key, = struct.unpack('<H', old.read(native.SB2 + 0xAC, 2))
    pockets = [(address, capacity, 0 if index == PC_POCKET else key)
               for index, (address, capacity) in enumerate(RANGES)]
    before = [rows_at(old, *pocket) for pocket in pockets]
    assert sum(count for rows in before for ident, count in rows if ident == ORB) == 1
    expected = [[(item, count) for item, count in rows if item != ORB] for rows in before]
    expected[4].append((ORB, 1))
    if (ORB, 1) in before[4]:
        expected[4] = before[4]
    assert len(expected[4]) <= pockets[4][1]

    native.ROM = rom.read_bytes()
    current = open_save(source)
    automatic = [rows_at(current, *pocket) for pocket in pockets]
    for (address, capacity, mask), actual, desired in zip(pockets, automatic, expected, strict=True):
        if actual != desired:
            assert [(item, count) for item, count in actual if item != ORB] == [
                (item, count) for item, count in desired if item != ORB]
            current.cpu.mem_write(address, encode_slots(desired, capacity, mask))
    planned = save_snapshot(current)
    planned_bag = bag_snapshot(current)
    pc_start = RANGES[PC_POCKET][0] - native.SB1
    pc_end = pc_start + RANGES[PC_POCKET][1] * 4
    assert original_state[0][:pc_start] == planned[0][:pc_start] and original_state[0][pc_end:] == planned[0][pc_end:]
    assert original_state[1:3] == planned[1:3]
    assert current.call(SAVE, 0xFFFF, native.RAM_LOCATIONS) == 1
    copy = b''.join(bytes(current.flash[index]) for index in range(32)) + source[FLASH_SIZE:]
    assert latest_complete(copy[:FLASH_SIZE])[0] > latest_complete(source[:FLASH_SIZE])[0]
    reopened = open_save(copy)
    assert save_snapshot(reopened) == planned and bag_snapshot(reopened) == planned_bag

    with TemporaryDirectory(prefix='next92-collection-') as folder:
        snapshots = []
        for image, flash in ((ORIGINAL, source), (rom, copy)):
            game = Session(image, Path(folder))
            try:
                boot_flash(game, flash[:FLASH_SIZE])
                assert flash_bytes(game) == flash[:FLASH_SIZE]
                snapshots.append(snapshot(game))
                if image == rom:
                    actual = [rows_at(reopened, *pocket) for pocket in pockets]
                    assert actual == expected
                    screens = verify_bag_screens(game, (ORB, 816, STELLAR_SHARD))
            finally:
                game.close()
    assert snapshots[0] == snapshots[1]
    assert ORIGINAL_SAVE.read_bytes() == source
    atomic_write(save_path, copy)
    return {'source_save_sha256': source_digest, 'save_sha256': sha256(copy).hexdigest(),
            'key_pocket': 5, 'orb_count': 1, 'pc_and_roster_equal': True,
            'automatic_load_migration': automatic == expected, 'bag_screens': screens}


def test(check=None, *, root=ROOT, rom=STAGED, save_path=STAGED_SAVE):
    receipt = json.loads((root / 'release-install.json').read_bytes())
    digest = receipt['sha256']
    assert sha256(rom.read_bytes()).hexdigest() == digest
    for name in (check,) if check else CHECKS:
        if name == 'quantity':
            from test_next92_bag_quantity_mgba import verify

            proof = verify(rom, digest)
        elif name == 'orb':
            from test_next92_orb_mgba import verify

            proof = verify(rom, digest)
        elif name == 'icons':
            from test_next92_terastal_icons_mgba import verify

            proof = verify(rom, digest)
        elif name == 'mask':
            from test_next92_terastal_mask_mgba import verify

            proof = verify(rom, digest, screenshot=root / 'next92-crystal-mask-preview.png')
        elif name == 'collection':
            proof = collection_save(receipt['source_save_sha256'], rom=rom, save_path=save_path)
        else:
            from test_next90_terastal_battle_mgba import verify as verify_battle
            from test_next90_terastal_selection_mgba import verify as verify_priority
            from test_next91_terastal_effects_mgba import verify as verify_effects

            proof = {'battle': verify_battle(rom, digest), 'priority': verify_priority(rom, digest),
                     'effects': verify_effects(rom, digest)}
        write_json(root / f'next92-{name}-{digest[:8]}.json', {'status': 'pass', 'rom_sha256': digest, **proof})
        print(f'Next92 {name} passed', flush=True)


def publish():
    receipt = json.loads((ROOT / 'release-install.json').read_bytes())
    digest, tag = receipt['sha256'], receipt['sha256'][:8]
    cold_name = f'cold-project-replay-{tag}.json'
    names = {name: f'next92-{name}-{tag}.json' for name in CHECKS}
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
    report = json.loads(staged_report.read_bytes())
    assert report['output_sha256'] == digest and report['transactions'] == receipt['transactions']
    write_json(ROOT / f'next92-verification-{tag}.json', {
        **cold, 'rom_filename': ROM_NAME, 'baseline_sha256': BASE,
        'collection_save_sha256': save_digest, 'collection_source_sha256': receipt['source_save_sha256'],
        'same_hash_reports': ['release-install.json', cold_name, *names.values()], 'gba_hardware_verified': False,
    })
    STAGED_SAVE.rename(named_save)
    staged_report.rename(named_report)
    staged.rename(named)
    print('Next92 verified', digest, flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'replay', 'test', 'publish'))
    parser.add_argument('--check', choices=CHECKS)
    args = parser.parse_args()
    {'freeze': freeze, 'replay': lambda: replay(ROOT, PREVIOUS, COLD_NAME),
     'test': lambda: run_tests(test, ROOT, ROM_NAME, args.check, generates_save=True), 'publish': publish}[args.action]()
