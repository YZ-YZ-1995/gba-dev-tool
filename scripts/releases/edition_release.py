"""Build and verify the three editions from a reviewed release project."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from build_next103 import (
    DELIVERY, FULL_DEX_SAVE, MODIFIER, PERMANENT, ROM_NAME, SAVE_SHA, STANDARD, _permanent, checked,
)
from build_next103_modifier import candidate
from release_tools import (
    ARTIFACTS, ROOT as WORKSPACE, Project, atomic_write, budget, load_fixture,
    write_journal, write_json,
)
from gba_tool.validation import reuse_rom_proofs
from gba_tool.native_trainer_integrity import EXPECTED as TRAINER_CHECKSUM


EDITIONS = {
    'standard': (STANDARD, ROM_NAME),
    'modifier': (MODIFIER, MODIFIER),
    'permanent': (PERMANENT, PERMANENT),
}


def _digest(payload):
    return sha256(payload).hexdigest()


def release_directory(version):
    return ARTIFACTS / f'ue56-next{version}-development'


def edition_filename(base_name, version):
    return base_name.replace('（next103）', f'（next{version}）')


def _verify_install_only(baseline, image, transactions):
    expected = bytearray(baseline)
    for transaction in transactions:
        for change in transaction.changes:
            offset = change.offset
            tail = offset + len(change.before)
            if offset == TRAINER_CHECKSUM and tail == offset + 4:
                # The modifier's own item contributes to its starting checksum.
                for index, (before, after) in enumerate(zip(change.before, change.after, strict=True)):
                    expected[offset + index] ^= before ^ after
                continue
            if expected[offset:tail] != change.before:
                raise ValueError(f'Variant differs from the installer baseline at {offset:#x}')
            expected[offset:tail] = change.after
    if expected != image:
        raise ValueError('Variant includes changes outside the release installer')


def release_fingerprints(version, proof_name):
    """Read the recorded hashes after checking the verdict for every edition."""
    root = release_directory(version)
    proof = json.loads((root / proof_name).read_bytes())
    if proof['status'] != 'pass':
        raise ValueError('The staged delivery has not passed verification')
    fingerprints = {}
    for edition in EDITIONS:
        report = proof['editions'][edition]
        if report['status'] != 'pass':
            raise ValueError(f'The {edition} ROM has not passed mGBA verification')
        fingerprints[edition] = report['rom_sha256']
    return fingerprints


def verified_stage(version, proof_name):
    """Return the archived edition bytes after checking hashes and standard build validation."""
    root = release_directory(version)
    fingerprints = release_fingerprints(version, proof_name)
    images = {edition: checked(root / edition_filename(base_name, version), fingerprints[edition])
              for edition, (_, base_name) in EDITIONS.items()}
    standard = json.loads((root / f'{ROM_NAME}.build.json').read_bytes())
    if (standard['output_sha256'] != fingerprints['standard']
            or any(issue['severity'] == 'error' for issue in standard['validation'])):
        raise ValueError('The staged standard ROM is missing its verified build report')
    return images


def _cold_build(directory, standard):
    project_path = directory / 'project'
    cold = Project.open(project_path)
    if cold.rom.data != standard:
        raise ValueError('The staged project did not replay to the installed image')
    with reuse_rom_proofs(cold.rom):
        cold.build(directory / ROM_NAME)


def stage_release(version, proof_name, fingerprints, install, verify, change_name):
    """Install on the previous release and archive all editions after independent checks.

    install(project) records ROM transactions and returns JSON-serializable evidence.
    verify(path, digest) must be a module-level function that returns status and rom_sha256.
    change_name is the version-specific key for the installer evidence in the receipt.
    """
    root = release_directory(version)
    if root.exists():
        verified_stage(version, proof_name)
        print(f'Verified stage already exists at {root}', flush=True)
        return

    previous_root = release_directory(version - 1)
    previous = json.loads((previous_root / 'release-install.json').read_bytes())
    previous_standard = previous_root / ROM_NAME
    project = load_fixture(previous_standard, fingerprints['standard'])
    source = project.rom.source
    old_standard = project.rom.data
    old_modifier = candidate(previous_standard, fingerprints['standard'])
    old_permanent, old_targets = _permanent(old_modifier, source, previous['forms'])
    if (old_modifier != checked(previous_root / edition_filename(MODIFIER, version - 1), fingerprints['modifier'])
            or old_permanent != checked(previous_root / edition_filename(PERMANENT, version - 1), fingerprints['permanent'])):
        raise ValueError('The existing variant tools did not reproduce the preserved release')

    installation = install(project)
    standard = project.rom.data
    transactions = project.rom.history
    if not transactions:
        raise ValueError('The verified baseline did not receive a release transaction')
    with TemporaryDirectory(dir=ARTIFACTS, prefix=f'next{version}-') as folder:
        directory = Path(folder)
        staged_standard = directory / 'release-staging.gba'
        atomic_write(staged_standard, standard)
        digest = _digest(standard)
        modifier = candidate(staged_standard, digest)
        permanent, targets = _permanent(modifier, source, previous['forms'])
        if targets != old_targets:
            raise ValueError('The set of permanent Mega forms changed')
        images = {'standard': standard, 'modifier': modifier, 'permanent': permanent}
        baselines = {'standard': old_standard, 'modifier': old_modifier, 'permanent': old_permanent}
        reports = {}
        with ProcessPoolExecutor(max_workers=len(EDITIONS)) as pool:
            checks = {}
            for edition, (_, base_name) in EDITIONS.items():
                image = images[edition]
                _verify_install_only(baselines[edition], image, transactions)
                path = staged_standard if edition == 'standard' else directory / edition_filename(base_name, version)
                if path != staged_standard:
                    atomic_write(path, image)
                fingerprint = _digest(image)
                print(f'Verifying {edition} ROM in mGBA ({fingerprint[:8]})', flush=True)
                checks[edition] = (fingerprint, pool.submit(verify, path, fingerprint))

            metadata = json.loads((previous_root / 'project/project.json').read_bytes())
            project_path = directory / 'project'
            atomic_write(project_path / 'base.gba', source)
            write_journal(project_path / 'project.json', metadata, project, standard)
            remaining = budget(project.rom)
            transaction_count = len(metadata['history'])
            del metadata, project

            print(f'Cold replay of {transaction_count} project transactions', flush=True)
            _cold_build(directory, standard)
            checked(directory / ROM_NAME, digest)

            for edition, (fingerprint, future) in checks.items():
                report = future.result()
                if report['status'] != 'pass' or report['rom_sha256'] != fingerprint:
                    raise ValueError(f'The {edition} report did not verify the staged ROM')
                reports[edition] = report

        staged_standard.unlink()

        atomic_write(directory / FULL_DEX_SAVE, checked(previous_root / FULL_DEX_SAVE, SAVE_SHA))
        receipt = {
            **previous, 'sha256': digest, 'baseline_sha256': fingerprints['standard'],
            'transactions': transaction_count, 'remaining': remaining, change_name: installation,
        }
        write_json(directory / 'release-install.json', receipt)
        write_json(directory / proof_name, {'status': 'pass', 'editions': reports})
        directory.rename(root)
    print(f'Verified stage is ready at {root}', flush=True)


def deliver_release(version, proof_name, fingerprints):
    """Update the legacy delivery directory from its recognized prior edition hashes."""
    images = verified_stage(version, proof_name)
    notes = (WORKSPACE / f'docs/next{version}-delivery.md').read_bytes()
    replacements = []
    for edition, (previous_name, _) in EDITIONS.items():
        path = DELIVERY / previous_name.replace('（next103）', '')
        current = path.read_bytes()
        image = images[edition]
        if current == image:
            continue
        if _digest(current) != fingerprints[edition]:
            raise ValueError(f'Refusing to replace an unrecognized ROM: {path.name}')
        replacements.append((path, image))
    for path, image in replacements:
        atomic_write(path, image, replace=True)
    note_path = DELIVERY / '更新说明.md'
    if not note_path.exists() or note_path.read_bytes() != notes:
        atomic_write(note_path, notes, replace=True)
    print('Delivered all three verified ROMs and the release notes.', flush=True)

