"""Extend the existing reminder with reviewed SV compatibility for old species."""
import hashlib
import struct

from . import teaching_extra
from .rom import RomError

ADDRESS = 0xADF494
SIZE = 484
SPECIES = 0x1110C00
DATA = {
    'catalog': (26, '09c327ddf1fe27fc6bea2079178b9cce03ae4a14ef5108f15cfaea3efe751d54'),
    'dict': (184, '98b119267fd9c20632125c4e2e3abb1fb8269d1837fae8905800a3027b4b9897'),
    'index': (1200, '5c51ae43a2e98d987b5164c1c17ab84dc5fce1daafe4b541b428fbf8e6da4609'),
}
READER = bytes.fromhex('f0b583b0028c13094b2b2bd21c235343184a9a5c5200184bd25a438e0093038e0193c38d0293868d0027144b380003e09b1c7f1c0d2f16d21400fc40e407f7d01c88b442f4d0029dac42f1d0019dac42eed0009dac42ebd0002908d045004c53401ce5e7002003b0f0bc02bc08470120f9e7c0461b0c11090006f1090000f109')
LEGAL = bytes.fromhex('70b516000c000500124b00f02bf800281cd1700719d5288c01094a2915d81c2141430d48085c40000c49405a00210c4a1388a34204d0921c491c0d29f8d304e0c840c00701d0042000e0002070bc02bc0847c046016cbe081b0c11090006f1090000f1091847')
WRAPPER = bytes.fromhex('80b5028c12094a2a01d8054a00e0034a00f008f880bc02bc0847c046d56abe080100f3091047')


def _data():
    result = {}
    for name, (size, digest) in DATA.items():
        raw = (teaching_extra.ROOT / f'ue56-legacy-teaching-{name}.bin').read_bytes()
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
            raise RomError('Legacy teaching data differs from reviewed input')
        result[name] = raw
    return result


def _payload(at, bundle):
    data = _data()
    catalog = 0x08000000 + at + 272
    dictionary = 0x08000000 + at + 300
    reloc = ((0x09f10000, catalog), (0x09f10600, dictionary))
    reader = teaching_extra._relocate(READER, reloc)
    legality = teaching_extra._relocate(LEGAL, (*reloc, (0x08be6c01, 0x08000000 + bundle + 405)))
    wrapper = teaching_extra._relocate(WRAPPER, ((0x09f30001, 0x08000000 + at + 1),
                                               (0x08be6ad5, 0x08000000 + bundle + 105)))
    payload = bytearray(b'\xff' * SIZE)
    for offset, content in ((0, reader), (128, legality), (232, wrapper),
                            (272, data['catalog']), (300, data['dict'])):
        payload[offset:offset + len(content)] = content
    return bytes(payload)


def _bundle(bundle, bits, at):
    result = bytearray(teaching_extra._bundle(bundle, bits))
    assert result[256 + 28:256 + 30] == bytes.fromhex('01d8')
    result[256 + 28:256 + 30] = bytes.fromhex('c046')
    needle = struct.pack('<I', 0x08000000 + bundle + 105)
    assert result[256:344].count(needle) == 1
    pos = result.index(needle, 256, 344)
    result[pos:pos + 4] = struct.pack('<I', 0x08000000 + at + 233)
    return bytes(result)


def _hooks(bundle, at):
    hooks = teaching_extra._hooks(bundle)
    hooks[0x1f019ac] = struct.pack('<HHI', 0x4b00, 0x4718, 0x08000000 + at + 129)
    return hooks


def dispatch_regions(project, bundle, bits):
    """Return the exact recognized reminder regions for native reference scans."""
    rom = project.rom
    expected_bundle = _bundle(bundle, bits, ADDRESS)
    expected_hooks = _hooks(bundle, ADDRESS)
    actual_bundle = rom.read(bundle, len(expected_bundle))
    actual_hooks = {at: rom.read(at, len(data)) for at, data in expected_hooks.items()}
    from .native_dlc_evolution_sites import normalize_tutor_dispatch
    normalized_bundle, owned = normalize_tutor_dispatch(rom, bundle, actual_bundle)
    if normalized_bundle != expected_bundle or actual_hooks != expected_hooks:
        from . import champions_md_learnsets as champions
        owned.extend(champions.recognizes_legacy_extension(project, bundle, expected_bundle, expected_hooks))
    return [(bundle, actual_bundle), *actual_hooks.items(), *owned]


def validate(project, bundle, bits):
    rom = project.rom
    try:
        data = _data()
        if (ADDRESS, ADDRESS + SIZE) not in rom.allocations:
            raise RomError('Legacy teaching payload is not allocated')
        if rom.read(ADDRESS, SIZE) != _payload(ADDRESS, bundle):
            raise RomError('Legacy teaching payload differs')
        dispatch_regions(project, bundle, bits)
        from .native_next103_species import grown_layout
        live_species = project.adapter.species_offset('species')
        grown = grown_layout(rom) if project.adapter.species_count > 1320 else None
        if ((project.adapter.species_count, live_species) != (1320, SPECIES)
                and (grown is None or live_species != grown['species'])):
            raise RomError('Legacy teaching species table differs')
        indices = bytes(rom.read(SPECIES + i * 28 + 27, 1)[0] for i in range(1200))
        if grown is not None and any(rom.read(live_species + i * 28 + 27, 1)[0] != index
                                     for i, index in enumerate(indices)):
            raise RomError('The expanded table changed a legacy teaching index')
        if indices != data['index']:
            from . import teaching_legacy_extended as extension
            if indices != extension.extended_index():
                from . import teaching_legacy_more as more
                if indices != more.extended_index():
                    from . import teaching_legacy_forms as forms
                    if indices != forms.extended_index():
                        from . import teaching_legacy_shared_forms as shared
                        if indices != shared.extended_index():
                            from . import teaching_legacy_extra_forms as extra
                            if indices != extra.extended_index():
                                raise RomError('Legacy teaching species indices differ')
                            forms.check_identity(project, extra.ADDITIONS)
                        forms.check_identity(project, shared.ADDITIONS)
                    forms.check_identity(project)
                end = more.EXTRA_ADDRESS + len(more.EXTRA_DATA)
                if ((more.EXTRA_ADDRESS, end) not in rom.allocations
                        or rom.read(more.EXTRA_ADDRESS, len(more.EXTRA_DATA)) != more.EXTRA_DATA):
                    raise RomError('Later-generation legacy teaching masks differ')
                more.check_identity(project)
            end = extension.EXTRA_ADDRESS + len(extension.EXTRA_DATA)
            if ((extension.EXTRA_ADDRESS, end) not in rom.allocations
                    or rom.read(extension.EXTRA_ADDRESS, len(extension.EXTRA_DATA)) != extension.EXTRA_DATA):
                raise RomError('Extended legacy teaching masks differ')
            extension._check_identity(project)
    except (RomError, OSError, struct.error, ValueError) as error:
        return [{'severity': 'error', 'message': 'Invalid legacy teaching: ' + str(error)}]
    return []


def install(project, expected_working_sha256):
    """Install in previously recovered space; caller owns the recovery transaction."""
    rom = project.rom
    if hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Legacy teaching requires the reviewed project state')
    if teaching_extra.validate(project):
        raise RomError('Existing extra teaching must validate before extension')
    bundle = struct.unpack('<I', rom.read(0x6e0b8, 4))[0] - 0x08000000 - 257
    ptr = teaching_extra.READER.index(struct.pack('<I', 0x09f10400))
    bits = struct.unpack('<I', rom.read(bundle + 104 + ptr, 4))[0] - 0x08000000
    if rom.read(bundle, teaching_extra.BUNDLE_BYTES) != teaching_extra._bundle(bundle, bits):
        raise RomError('Legacy teaching requires the original extra teaching bundle')
    if project.adapter.species_count != 1320 or project.adapter.species_offset('species') != SPECIES:
        raise RomError('Legacy teaching requires the reviewed species table')
    data = _data()
    if any(rom.read(SPECIES + i * 28 + 27, 1) != b'\x00' for i in range(1200)):
        raise RomError('Legacy teaching species index bytes are already in use')
    species_before = rom.read(SPECIES, 1320 * 28)
    with rom.transaction('Install reviewed legacy SV teaching'):
        rom.allocate(SIZE, at=ADDRESS)
        rom.write(ADDRESS, _payload(ADDRESS, bundle))
        for i, value in enumerate(data['index']):
            if value:
                rom.write(SPECIES + i * 28 + 27, bytes([value]))
        rom.write(bundle, _bundle(bundle, bits, ADDRESS))
        rom.write(0x1f019ac, _hooks(bundle, ADDRESS)[0x1f019ac])
        expected = bytearray(species_before)
        for i, value in enumerate(data['index']):
            expected[i * 28 + 27] = value
        if rom.read(SPECIES, len(expected)) != expected:
            raise RomError('Legacy teaching changed another species data byte')
        errors = validate(project, bundle, bits)
        if errors:
            raise RomError(errors[0]['message'])
    return {'species': 490, 'assignments': 1250, 'offset': ADDRESS, 'bytes': SIZE}
