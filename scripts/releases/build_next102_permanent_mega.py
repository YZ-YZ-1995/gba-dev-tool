"""Build the standalone next102 modifier ROM with permanent native Mega forms."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import struct
from types import SimpleNamespace

from build_next102_modifier import OUTPUT as SOURCE_ROM, RELEASE
from release_tools import ROOT, atomic_write, write_json
from gba_tool import native_trainer_integrity
from gba_tool.rom_profiles import VERIFIED_SHA256


SOURCE_SHA = '8aa2cd6981b763d3e6fb64a9b283faab51cf2868b901a7a59c58ae5f87f97479'
SAVE_SHA = '0cfa3a4af3daca101112979e37b5fc5db3b625113f1338e7222fe731c5293010'
DELIVERY = ROOT / 'outputs/究极绿宝石V5.5.1-next102交付'
VARIANT = RELEASE / '究极绿宝石V5.5.1（next102）-含修改器-永久Mega.gba'
VERIFICATION = RELEASE / 'next102-permanent-mega-verification.json'
EDITOR_VERIFICATION = RELEASE / 'next102-permanent-mega-modifier.json'
REVERSION_SCAN = 0x1D61DC4
BEFORE = bytes.fromhex('0278ff2a02d1')
AFTER = bytes.fromhex('0268ff2a02d1')
EVOLUTION_POINTER = 0x1D0020C
GBA_BASE = 0x08000000
MEGA_TARGETS = frozenset((*range(902, 942), *range(944, 952), 1106))


def candidate():
    image = bytearray(SOURCE_ROM.read_bytes())
    if (len(image) != 0x2000000 or sha256(image).hexdigest() != SOURCE_SHA
            or image[REVERSION_SCAN:REVERSION_SCAN + len(BEFORE)] != BEFORE):
        raise ValueError('The verified next102 modifier ROM is required')

    # Keep the FA and FD transformations temporary. FB and FC are normally
    # used for Mega Stones and Dragon Ascent, respectively.
    table = struct.unpack_from('<I', image, EVOLUTION_POINTER)[0] - GBA_BASE
    count = struct.unpack_from('<I', image, EVOLUTION_POINTER + 4)[0]
    results = {method: [] for method in range(0xFA, 0xFF)}
    if count != 1320 or not 0 <= table <= len(image) - count * 40:
        raise ValueError('The next102 evolution table differs')
    for species in range(count):
        start = table + species * 40
        for method, trigger, target, _ in struct.iter_unpack('<4H', image[start:start + 40]):
            if method & 0xFF == 0xFF and (method != 0xFF or trigger):
                raise ValueError(f'Unexpected original reversion method word for {species}')
            if method in results:
                results[method].append((species, trigger, target))
    if (results[0xFA] != [(1068, 0, 1070), (1069, 0, 1090)]
            or results[0xFD] != [(404, 344, 942), (405, 345, 943)] or results[0xFE]
            or results[0xFC] != [(406, 620, 944)] or len(results[0xFB]) != 100):
        raise ValueError('The next102 native forms inventory differs')
    routes = [entry for method in (0xFB, 0xFC) for entry in results[method]
              if entry[0] != entry[2]]
    # The Wishing Piece row uses this method for a Gigantamax variant. The
    # obsolete Darkrai row points to a species that is now a Meowth form.
    excluded = {route for route in routes if route[2] not in MEGA_TARGETS}
    if ({(base, target) for base, _, target in excluded} != {(6, 252), (544, 1107)}
            or len(excluded) != 2 or (6, 702, 252) not in excluded):
        raise ValueError('The permanent Mega route inventory differs')
    persistent = [route for route in routes if route[2] in MEGA_TARGETS]
    if {route[2] for route in persistent} != MEGA_TARGETS:
        raise ValueError('The native Mega species inventory differs')

    source = (RELEASE / 'project/base.gba').read_bytes()
    if sha256(source).hexdigest() != VERIFIED_SHA256:
        raise ValueError('The trainer integrity baseline differs')
    trainer_rom = SimpleNamespace(data=image, source=source, sha256=VERIFIED_SHA256)
    previous = struct.unpack_from('<I', image, native_trainer_integrity.EXPECTED)[0]
    original_checksum = native_trainer_integrity.checksum(trainer_rom)
    for target in sorted(MEGA_TARGETS):
        row_start = table + target * 40
        matches = [(index, source) for index, (method, param, source, extra) in enumerate(
            struct.iter_unpack('<4H', image[row_start:row_start + 40]))
            if method == 0xFF and param == extra == 0]
        if len(matches) != 1 or matches[0][1] not in {base for base, _, end in persistent if end == target}:
            raise ValueError(f'Unverified native Mega reversion row for {target}')
        # Only battle cleanup reads the full method/parameter word. Other
        # readers still have the original method and the original species.
        struct.pack_into('<H', image, row_start + matches[0][0] * 8 + 2, 1)
    image[REVERSION_SCAN:REVERSION_SCAN + len(AFTER)] = AFTER
    updated_checksum = native_trainer_integrity.checksum(trainer_rom)
    if original_checksum ^ updated_checksum != 0x10000:
        raise ValueError('Unexpected trainer integrity checksum delta')
    struct.pack_into('<I', image, native_trainer_integrity.EXPECTED, updated_checksum)
    return bytes(image), {'source_sha256': SOURCE_SHA, 'rom_sha256': sha256(image).hexdigest(),
                          'persistent_routes': persistent, 'permanent_species': sorted(MEGA_TARGETS),
                          'temporary_routes': results[0xFA] + results[0xFD],
                          'trainer_integrity': {'before': previous, 'after': updated_checksum}}


def build():
    image, receipt = candidate()
    if VARIANT.exists():
        if VARIANT.read_bytes() != image:
            raise FileExistsError(VARIANT)
    else:
        atomic_write(VARIANT, image)
    print(receipt['rom_sha256'], flush=True)


def deliver():
    image, receipt = candidate()
    proof = json.loads(VERIFICATION.read_bytes())
    editor_proof = json.loads(EDITOR_VERIFICATION.read_bytes())
    if any(result['status'] != 'pass' or result['rom_sha256'] != receipt['rom_sha256']
           for result in (proof, editor_proof)):
        raise ValueError('The permanent Mega ROM needs matching gameplay verification')
    original_save = DELIVERY / SOURCE_ROM.with_suffix('.sav').name
    save = original_save.read_bytes()
    if (sha256(save).hexdigest() != SAVE_SHA or VARIANT.read_bytes() != image
            or proof['archive_sha256'] != SAVE_SHA or editor_proof['checks']['pc']['old_save_sha256'] != SAVE_SHA):
        raise ValueError('The candidate ROM and paired save must match their verified copies')

    for path, payload in ((DELIVERY / VARIANT.with_suffix('.sav').name, save), (DELIVERY / VARIANT.name, image)):
        if path.exists():
            if path.read_bytes() != payload:
                raise FileExistsError(path)
        else:
            atomic_write(path, payload)
    summary = {
        'status': 'pass', **receipt, 'save_sha256': SAVE_SHA,
        'verification': [VERIFICATION.name, EDITOR_VERIFICATION.name],
    }
    report = RELEASE / 'next102-permanent-mega-release.json'
    if report.exists():
        if json.loads(report.read_bytes()) != json.loads(json.dumps(summary)):
            raise ValueError('The existing release report differs')
    else:
        write_json(report, summary)
    notes = (ROOT / 'docs/next102-delivery.md').read_bytes()
    atomic_write(DELIVERY / '更新说明.md', notes, replace=True)
    print(receipt['rom_sha256'], flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'deliver'))
    args = parser.parse_args()
    {'build': build, 'deliver': deliver}[args.action]()
