"""Shared build and replay routines for retained releases."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / 'artifacts'
for directory in ('src', 'tests', 'artifacts/research_lib', 'scripts/releases/checks'):
    sys.path.insert(0, str(ROOT / directory))

from gba_tool.project import Project, atomic_write, encode_journal, journal_entry
from gba_tool.rom import RomImage
from gba_tool.table_compaction import _holes
from gba_tool.validation import reuse_rom_proofs


def load_fixture(path, expected_sha256):
    """Load a reviewed image with the allocation state of its matching journal."""
    source = path.parent / 'project/base.gba'
    metadata = json.loads(source.with_name('project.json').read_bytes())
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if digest != expected_sha256 or digest != metadata['working_sha256']:
        raise ValueError('The approved ROM and its project metadata must match')

    project = Project(source.parent, RomImage(source.read_bytes()), source)
    for row in metadata.get('free_space', []):
        project.approve_free(row['start'], row['end'], row['evidence'])
    project.resources.restore_write_regions(metadata.get('resource_regions', []))
    project.space_recovery.authorize_owned()
    last = journal_entry(metadata, metadata['history'][-1])
    project.rom._data, project.rom._snapshot = bytearray(data), data
    project.rom.allocations = [tuple(span) for span in last['allocations_after']]
    project.rom.recycled_ranges = [tuple(span) for span in last['recycled_after']]
    project.adapter._sync_layout()
    return project


def approved_holes(rom):
    pools = [(start, end) for start, end, _ in rom.free_ranges] + rom.recycled_ranges
    return _holes(sorted(pools), rom.allocations)


def budget(rom):
    holes = approved_holes(rom)
    aligned = sorted((end - ((start + 3) & ~3), start, end) for start, end in holes)
    return {'free_bytes': sum(end - start for start, end in holes), 'holes': len(holes),
            'largest_contiguous': max(aligned, default=(0,))[0], 'largest_spans': aligned[-16:][::-1]}


def write_json(path, result):
    atomic_write(path, (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def write_journal(destination, metadata, project, image):
    metadata['history'].extend(Project._serialize(entry) for entry in project.rom.history)
    metadata['working_sha256'] = sha256(image).hexdigest()
    atomic_write(destination, encode_journal(metadata), replace=destination.exists())
    return metadata['working_sha256']


def replay(root, previous_root=None, rom_name='cold-build.gba'):
    """Replay a released journal read-only, or build an unpublished candidate."""
    receipt = json.loads((root / 'release-install.json').read_bytes())
    published = root / receipt['rom_filename']
    is_published = published.is_file()
    candidate = published if is_published else root / 'release-staging.gba'
    image = candidate.read_bytes()
    digest = sha256(image).hexdigest()
    assert digest == receipt['sha256'] and len(image) == 32 * 1024 * 1024
    assert image[0xBD] == ((-sum(image[0xA0:0xBD]) - 0x19) & 0xFF) == 0x85
    print(f"Replaying {receipt['transactions']} transactions for {root.name}", flush=True)
    project = Project.open(root / 'project')
    assert project.rom.data == image and len(project.rom.history) == receipt['transactions']

    output = published if is_published else root / rom_name
    if not is_published:
        with reuse_rom_proofs(project.rom):
            project.build(output)
        assert output.read_bytes() == image
    actual = json.loads(output.with_suffix('.gba.build.json').read_bytes())
    assert actual['source_sha256'] == sha256(project.rom.source).hexdigest()
    assert actual['output_sha256'] == digest and actual['transactions'] == receipt['transactions']
    validation = project.validate() if is_published else actual['validation']
    assert validation == actual['validation']
    assert not any(issue['severity'] == 'error' for issue in validation)
    if previous_root is not None:
        previous_report, = previous_root.glob('究极绿*.gba.build.json')
        previous = json.loads(previous_report.read_bytes())
        assert validation == previous['validation']

    result = {'status': 'pass', 'sha256': digest, 'bytes': len(image), 'header_checksum': image[0xBD],
              'rom_filename': output.name, 'transactions': receipt['transactions'], 'errors': 0,
              'inherited_warnings': len(validation), 'remaining': receipt['remaining'],
              'named_build_matches_candidate_and_cold_replay': True}
    if not is_published:
        write_json(root / f'cold-project-replay-{digest[:8]}.json', result)
    print(json.dumps(result, ensure_ascii=True), flush=True)


def run_tests(test, root, rom_name, check=None, *, save_name=None, generates_save=False):
    """Exercise a candidate in its stage, or a published ROM in a temporary directory."""
    published = root / rom_name
    args = () if check is None else (check,)
    if not published.is_file():
        test(*args)
        return
    with TemporaryDirectory(prefix=f'{root.name}-') as directory:
        temporary = Path(directory)
        (temporary / 'release-install.json').write_bytes((root / 'release-install.json').read_bytes())
        kwargs = {'root': temporary, 'rom': published}
        if generates_save:
            kwargs['save_path'] = temporary / 'collection-staging.sav'
        elif save_name is not None:
            kwargs['save_path'] = root / save_name
        test(*args, **kwargs)
