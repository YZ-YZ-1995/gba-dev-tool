"""Build and publish the three next103 ROMs from the verified next102 project."""

from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from build_next102 import FULL_DEX_SAVE, ROM_NAME, ROOT as PREVIOUS, SAVE_NAME
from build_next102_permanent_mega import AFTER, BEFORE, MEGA_TARGETS, REVERSION_SCAN
from release_tools import ARTIFACTS, ROOT as WORKSPACE, atomic_write, budget, load_fixture, replay, write_journal, write_json
from gba_tool import native_trainer_integrity
from gba_tool.rom import GBA_BASE


BASE_SHA = '69c16455b8b7a22d32b502f430e2aaf3a6dc0bad8f012b6adecafe06701647f7'
SAVE_SHA = '0cfa3a4af3daca101112979e37b5fc5db3b625113f1338e7222fe731c5293010'
ROOT = ARTIFACTS / 'ue56-next103-development'
DELIVERY = WORKSPACE / 'outputs/究极绿宝石V5.5.1-游戏交付'
STAGE = 'release-staging.gba'
MODIFIER = '究极绿宝石V5.5.1（next103）-含修改器.gba'
PERMANENT = '究极绿宝石V5.5.1（next103）-含修改器-永久Mega.gba'
STANDARD = '究极绿宝石V5.5.1（next103）-标准版.gba'


def _fingerprint(payload):
    return sha256(payload).hexdigest()


def read_receipt():
    return json.loads((ROOT / 'release-install.json').read_bytes())


def checked(path, digest):
    payload = path.read_bytes()
    if _fingerprint(payload) != digest:
        raise ValueError(f'Unexpected build fingerprint for {path.name}')
    return payload


def _write_same(path, payload):
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(path)
    else:
        atomic_write(path, payload)


def freeze():
    from gba_tool import native_commander, native_next103_mega_routes, native_next103_mega_rows, native_next103_species

    if ROOT.exists():
        raise FileExistsError(ROOT)
    metadata = json.loads((PREVIOUS / 'project/project.json').read_bytes())
    if metadata['working_sha256'] != BASE_SHA or metadata['future']:
        raise ValueError('The next102 standard project must be clean and verified')
    project = load_fixture(PREVIOUS / ROM_NAME, BASE_SHA)
    rom = project.rom
    forms = native_next103_mega_rows.forms(project)
    if tuple(form.species for form in forms) != tuple(range(1320, 1367)):
        raise ValueError('The expected 47 independent Mega species are required')
    native_next103_species.approve(project)
    metadata['free_space'] = project.free_space_evidence

    def put(payload):
        at = native_next103_species.allocate_asset(project, len(payload))
        rom.write(at, payload)
        return GBA_BASE + at

    with rom.transaction('Install 47 independent next103 Mega forms'):
        rows = native_next103_mega_rows.rows(project, forms, allocate=put)
        tables = native_next103_species.extend(project, [form.base_species for form in forms], rows)
        commander = native_commander.relocate_saved_pose_ids(project)
        routing = native_next103_mega_routes.install(project, forms, allocate=put)
    integrity = native_trainer_integrity.refresh_if_installed(project)
    project.adapter._sync_layout()
    if project.adapter.species_count != 1367:
        raise ValueError('Desktop editor did not recognize all next103 species')
    image = rom.data
    if len(image) != 0x2000000:
        raise ValueError('The next103 ROM must fit a 32 MiB GBA image')
    with TemporaryDirectory(dir=ARTIFACTS, prefix='next103-freeze-') as directory:
        stage = Path(directory)
        atomic_write(stage / 'project/base.gba', rom.source)
        atomic_write(stage / STAGE, image)
        atomic_write(stage / FULL_DEX_SAVE, checked(PREVIOUS / FULL_DEX_SAVE, SAVE_SHA))
        digest = write_journal(stage / 'project/project.json', metadata, project, image)
        write_json(stage / 'release-install.json', {
            'status': 'pass', 'sha256': digest, 'baseline_sha256': BASE_SHA, 'rom_filename': ROM_NAME,
            'transactions': len(metadata['history']), 'full_dex_sha256': SAVE_SHA,
            'forms': [asdict(form) for form in forms], 'tables': tables,
            'routing': {name: routing[name] for name in ('item_targets', 'addresses')},
            'commander': commander,
            'trainer_integrity': integrity, 'remaining': budget(rom),
        })
        stage.rename(ROOT)
    print('Next103 standard candidate frozen', digest, flush=True)


def _permanent(modifier, source, forms):
    from types import SimpleNamespace
    from gba_tool.rom_profiles import VERIFIED_SHA256

    image = bytearray(modifier)
    rom = SimpleNamespace(data=image, source=source, sha256=VERIFIED_SHA256)
    if image[REVERSION_SCAN:REVERSION_SCAN + len(BEFORE)] != BEFORE:
        raise ValueError('Native party reversion hook differs')
    image[REVERSION_SCAN:REVERSION_SCAN + len(AFTER)] = AFTER
    evolution = struct.unpack_from('<I', image, 0x1D0020C)[0] - GBA_BASE
    targets = MEGA_TARGETS | {form['species'] for form in forms}
    for species in sorted(targets):
        start = evolution + species * 40
        slots = [i for i, (method, parameter, _, extra) in enumerate(
            struct.iter_unpack('<4H', image[start:start + 40])) if method == 0xFF and parameter == extra == 0]
        if len(slots) != 1:
            raise ValueError(f'Unverified Mega return row for {species}')
        struct.pack_into('<H', image, start + slots[0] * 8 + 2, 1)
    expected = native_trainer_integrity.checksum(rom)
    struct.pack_into('<I', image, native_trainer_integrity.EXPECTED, expected)
    return bytes(image), sorted(targets)


def variants():
    from build_next103_modifier import candidate

    receipt = read_receipt()
    standard = ROOT / ROM_NAME
    if not standard.exists():
        standard = ROOT / STAGE
    checked(standard, receipt['sha256'])
    modifier = candidate(standard, receipt['sha256'])
    permanent, targets = _permanent(modifier, (ROOT / 'project/base.gba').read_bytes(), receipt['forms'])
    _write_same(ROOT / MODIFIER, modifier)
    _write_same(ROOT / PERMANENT, permanent)
    variants = {STANDARD: receipt['sha256'], MODIFIER: _fingerprint(modifier), PERMANENT: _fingerprint(permanent)}
    _write_same(ROOT / 'next103-variants.json', (
        json.dumps({'roms': variants, 'permanent_species': targets}, ensure_ascii=False, indent=2) + '\n'
    ).encode('utf-8'))
    print(json.dumps(variants, ensure_ascii=True), flush=True)


def publish_standard():
    receipt = read_receipt()
    digest = receipt['sha256']
    published = ROOT / ROM_NAME
    stage = published if published.is_file() else ROOT / 'cold-build.gba'
    image = checked(stage, digest)
    cold = json.loads((ROOT / f'cold-project-replay-{digest[:8]}.json').read_bytes())
    build_report = stage.with_suffix('.gba.build.json').read_bytes()
    if (cold['errors'] or cold['status'] != 'pass' or cold['sha256'] != digest
            or json.loads(build_report)['output_sha256'] != digest):
        raise ValueError('The named next103 standard ROM requires matching cold replay')
    _write_same(ROOT / f'{ROM_NAME}.build.json', build_report)
    _write_same(ROOT / SAVE_NAME, (PREVIOUS / SAVE_NAME).read_bytes())
    _write_same(published, image)


def accept():
    variants = json.loads((ROOT / 'next103-variants.json').read_bytes())
    roms = variants['roms']
    native_file = 'next103-compiled-mega-native.json'
    native = json.loads((ROOT / native_file).read_bytes())
    kept = native['permanent']['preserved']
    if (native['status'] != 'pass' or native['rom_sha256'] != roms[STANDARD]
            or native['modifier']['rom_sha256'] != roms[MODIFIER]
            or native['permanent']['rom_sha256'] != roms[PERMANENT]
            or len(native['mega_targets']) != 47
            or sorted(int(ident) for ident, result in kept.items() if int(ident) == result)
            != variants['permanent_species']):
        raise ValueError('Native verification must cover the 47 routes and all 96 permanent forms')
    proofs = {}
    for edition, name in (('standard', STANDARD), ('modifier', MODIFIER), ('permanent', PERMANENT)):
        path = ROOT / f'next103-{edition}-mgba.json'
        result = json.loads(path.read_bytes())
        if (result['status'] != 'pass' or result['rom_sha256'] != roms[name]
                or result['archive_sha256'] != SAVE_SHA or result.get('structure_only')):
            raise ValueError(f'The {edition} mGBA report does not cover the published game and save')
        proofs[edition] = path.name
    proof = {
        'status': 'pass', 'roms': roms, 'save_sha256': SAVE_SHA, 'native': native_file, 'reports': proofs,
    }
    _write_same(ROOT / 'next103-play-verification.json', (
        json.dumps(proof, ensure_ascii=False, indent=2) + '\n'
    ).encode('utf-8'))


def deliver():
    if DELIVERY.exists():
        raise FileExistsError(DELIVERY)
    roms = json.loads((ROOT / 'next103-variants.json').read_bytes())['roms']
    save = checked(ROOT / FULL_DEX_SAVE, SAVE_SHA)
    proof = json.loads((ROOT / 'next103-play-verification.json').read_bytes())
    if proof['status'] != 'pass' or proof['roms'] != roms or proof['save_sha256'] != SAVE_SHA:
        raise ValueError('Gameplay verification must match all three published ROMs and their save')
    with TemporaryDirectory(dir=DELIVERY.parent, prefix='next103-delivery-') as directory:
        stage = Path(directory)
        for name, digest in roms.items():
            source = ROOT / (ROM_NAME if name == STANDARD else name)
            output_name = name.replace('（next103）', '')
            atomic_write(stage / output_name, checked(source, digest))
            atomic_write(stage / Path(output_name).with_suffix('.sav').name, save)
        atomic_write(stage / '更新说明.md', (WORKSPACE / 'docs/next103-delivery.md').read_bytes())
        stage.rename(DELIVERY)
    print('Next103 standard, modifier, and permanent Mega delivered', flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    actions = {'freeze': freeze, 'replay': lambda: replay(ROOT), 'publish-standard': publish_standard,
               'variants': variants, 'accept': accept, 'deliver': deliver}
    parser.add_argument('action', choices=tuple(actions))
    actions[parser.parse_args().action]()
