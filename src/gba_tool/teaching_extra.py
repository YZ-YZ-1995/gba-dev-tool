"""Optional extra teaching at the existing UE55 move reminder NPC."""
import hashlib
from pathlib import Path
import struct

from .adapters import encode_text
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

ROOT = Path(__file__).parent / 'data'
HOOKS = {0x6e0b8: bytes.fromhex('7da9d609'), 0x6e260: bytes.fromhex('85a9d609'),
         0x2013d6: bytes.fromhex('0f00a51520'), 0x201452: bytes.fromhex('0f00531620'),
         0x1f019ac: bytes.fromhex('f0b544465f465646')}
READER = bytes.fromhex('f0b585b0028c1d4bd318782b2fd2009133225a43418e0191018e0291c18d0391808d04900027164b164e380003e09b1c7f1c332f1cd2d51907242c40ed08ad5de540ec07f3d01d88049ca542efd003998d42ecd002998d42e9d001998d42e6d00099002908d044000d53401cdfe7002005b0f0bc02bc08470120f9e750fbffff0000f1090004f109')
DISPATCH = bytes.fromhex('80b5104a1288012a0bd10d4a12680e4b9a4206d1028c094bd218772a01d80c4a02e00a4a002902d000f014f802e0083200f010f880bc02bc0847c04650fbffff1c730302e475030234e652087da9d6090121f5081047')
LEGALITY = bytes.fromhex('70b516000c000500134b00f02df800281ed170071bd5288c10494118772916d83320484300210e4a1388a34204d0921c491c3329f8d30ae0401807210140c008084a805cc840c00701d0042000e0002070bc02bc0847c046c122f50850fbffff8020f508388362091847')
BUNDLE_BYTES = 528


def _data():
    catalog = (ROOT / 'ue56-extra-teaching-catalog.bin').read_bytes()
    bits = (ROOT / 'ue56-extra-teaching-compact.bin').read_bytes()
    if (len(catalog) != 102 or len(bits) != 765
            or hashlib.sha256(catalog).hexdigest() != '345542149b7adf8ce2b1b0d7ee4f1d2a34b66ccbb72a2ec9b31f33a0d39b23ac'
            or hashlib.sha256(bits).hexdigest() != '455c2287f80c71794e89e5eb0e974138ae39661c081dc5105125745a66bc178e'):
        raise RomError('Extra teaching tables differ from the reviewed source')
    return catalog, bits


def authorize(rom):
    for at, expected in HOOKS.items():
        if rom.source[at:at + len(expected)] != expected:
            raise RomError('Extra teaching native hook differs')
        if not rom._writable(at, at + len(expected)):
            rom.authorize(at, at + len(expected), 'Verified extra teaching NPC and reader hooks')


def _relocate(template, pairs):
    positions = []
    for old, new in pairs:
        needle = struct.pack('<I', old)
        if template.count(needle) != 1:
            raise RomError('Extra teaching code relocation differs')
        positions.append((template.index(needle), new))
    result = bytearray(template)
    for offset, new in positions:
        struct.pack_into('<I', result, offset, new)
    return bytes(result)


def _bundle(at, bit_at):
    catalog, _ = _data()
    result = bytearray(b'\xff' * BUNDLE_BYTES)
    result[:102] = catalog
    reader = _relocate(READER, ((0x09f10400, 0x08000000 + bit_at), (0x09f10000, 0x08000000 + at)))
    result[104:104 + len(reader)] = reader
    result[244:256] = struct.pack('<HHHHI', 0x2100, 0x4a01, 0x4710, 0x46c0, 0x08000000 + at + 257)
    old = struct.pack('<I', 0x08f52101)
    if DISPATCH.count(old) != 1:
        raise RomError('Extra teaching dispatch relocation differs')
    dispatch = DISPATCH.replace(old, struct.pack('<I', 0x08000000 + at + 105))
    result[256:256 + len(dispatch)] = dispatch
    prompt = encode_text('要学习额外招式吗？')
    script = (b'\x0f\x00' + struct.pack('<I', 0x08000000 + at + 384) + b'\x09\x05'
              + bytes.fromhex('1906800d800f00a515200805dc132008'))
    cleanup = bytes.fromhex('0f0053162008090416068000006b02')
    result[344:344 + len(script)] = script
    result[368:368 + len(cleanup)] = cleanup
    result[384:384 + len(prompt)] = prompt
    legality = _relocate(LEGALITY, ((0x08f522c1, 0x08000000 + at + 513),
                                    (0x09628338, 0x08000000 + bit_at),
                                    (0x08f52080, 0x08000000 + at)))
    result[404:404 + len(legality)] = legality
    result[512:528] = HOOKS[0x1f019ac] + struct.pack('<HHI', 0x4b00, 0x4718, 0x09f019b5)
    return bytes(result)


def _hooks(at):
    return {0x6e0b8: struct.pack('<I', 0x08000000 + at + 257),
            0x6e260: struct.pack('<I', 0x08000000 + at + 245),
            0x2013d6: b'\x05' + struct.pack('<I', 0x08000000 + at + 344),
            0x201452: b'\x05' + struct.pack('<I', 0x08000000 + at + 368),
            0x1f019ac: struct.pack('<HHI', 0x4b00, 0x4718, 0x08000000 + at + 405)}


def validate(project):
    rom = project.rom
    if all(rom.read(at, len(expected)) == expected for at, expected in HOOKS.items()):
        return []
    try:
        at = struct.unpack('<I', rom.read(0x6e0b8, 4))[0] - 0x08000000 - 257
        if (at, at + BUNDLE_BYTES) not in rom.allocations:
            raise RomError('Extra teaching bundle has no allocation')
        pointer_at = READER.index(struct.pack('<I', 0x09f10400))
        pointer = struct.unpack('<I', rom.read(at + 104 + pointer_at, 4))[0]
        bit_at = pointer - 0x08000000
        catalog, bits = _data()
        if (bit_at, bit_at + len(bits)) not in rom.allocations or rom.read(bit_at, len(bits)) != bits:
            raise RomError('Extra teaching bit table differs or is not allocated')
        if rom.read(at, BUNDLE_BYTES) != _bundle(at, bit_at):
            from . import teaching_legacy
            return teaching_legacy.validate(project, at, bit_at)
        for hook, expected in _hooks(at).items():
            if rom.read(hook, len(expected)) != expected:
                raise RomError('Extra teaching hooks disagree')
        if project.adapter.species_count != 1320:
            raise RomError('Extra teaching requires the verified 120 added species')
    except (RomError, OSError, struct.error, ValueError) as error:
        return [{'severity': 'error', 'message': 'Invalid extra teaching: ' + str(error)}]
    return []


def install(project, expected_working_sha256, learning_report):
    """Install the reviewed 120-species mapping as one undoable transaction."""
    rom = project.rom
    if (rom.sha256 != VERIFIED_SHA256 or project.adapter.id != 'ultimate-emerald-55'
            or hashlib.sha256(rom.data).hexdigest() != expected_working_sha256):
        raise RomError('Extra teaching requires the exact reviewed project state')
    if project.adapter.species_count != 1320 or any(rom.read(at, len(v)) != v for at, v in HOOKS.items()):
        raise RomError('Extra teaching requires 120 species and untouched original hooks')
    catalog, bits = _data()
    rows = learning_report['result']['learning']['ready']
    resolved = learning_report['result']['learning']['mapping']['resolved']
    missing = learning_report['unrepresented_teachable_moves']
    symbols = sorted(missing)
    ids = [resolved[key] for key in symbols]
    if len(rows) != 120 or len(ids) != 51 or len(set(ids)) != 51 or struct.pack('<51H', *ids) != catalog:
        raise RomError('Extra teaching move identities differ')
    expected = bytearray(765)
    positions = {move: i for i, move in enumerate(ids)}
    for species, row in enumerate(sorted(rows, key=lambda x: x['target_id'])):
        if row['target_id'] != 1200 + species:
            raise RomError('Extra teaching species identities differ')
        if project.adapter.get_record('level_up', row['target_id'])['moves'] != row['fields']['level_up']['moves']:
            raise RomError('Extra teaching source species learning row differs')
        moves = {entry['target_id'] for entry in row['unrepresented_teachable']}
        if len(moves) != len(row['unrepresented_teachable']) or len(moves) > 24:
            raise RomError('Extra teaching move list has duplicates or exceeds the native menu')
        for move in moves:
            bit = species * 51 + positions[move]
            expected[bit // 8] |= 1 << (bit % 8)
    if bytes(expected) != bits:
        raise RomError('Extra teaching compatibility data differs')
    with rom.transaction('Install extra teaching at original move reminder'):
        bit_at = rom.allocate(len(bits))
        bundle_at = rom.allocate(BUNDLE_BYTES)
        rom.write(bit_at, bits)
        rom.write(bundle_at, _bundle(bundle_at, bit_at))
        for at, data in _hooks(bundle_at).items():
            rom.write(at, data)
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'bits_offset': bit_at, 'bits_bytes': len(bits), 'bundle_offset': bundle_at,
            'bundle_bytes': BUNDLE_BYTES, 'species': 120, 'move_ids': 51, 'assignments': 976}
