"""Use pinned Ogerpon mask sprites in the original battle sprite slots."""

from functools import lru_cache, partial
from hashlib import sha256
import struct

from . import gen9_assets, native_ogerpon_masks as masks
from .dragonize import _allocate_best
from .resources import decode_indexed_png, encode_4bpp_tiles, lz77_compress, lz77_decompress
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes, _pack
from .wind_abilities import _assemble, _call, _jump, hook
from .validation import rom_proof


SEED, DISPATCH = 0x1D52730, 0x1D52784
BEFORE = {
    SEED: bytes.fromhex('039a0b212000e5f7b5fc'),
    DISPATCH: bytes.fromhex('79683300049a0698059f00f06bf9264b32002100049800f063f9'),
}
DEPENDENCIES = (
    (0x5DC0C, 0x5DC14), (0x5DD7C, 0x5DD84),
    (0x1D526EC, SEED), (SEED + 10, DISPATCH), (DISPATCH + 26, 0x1D52814),
    (0x1D52840, 0x1D5284E), (0x1D52950, 0x1D52964), (0x1D52A64, 0x1D52A6C),
    (0x6E708, 0x6E758), (0x6E75C, 0x6E77C), (0x6E780, 0x6E790),
    (0x2E7090, 0x2E7094), (0x2E93D4, 0x2E9430),
)
GET_MON_DATA, NATIVE_PALETTE = 0x09D380A5, 0x0806E741
LZ_WORK_RAM, MEMCPY = 0x082E7091, 0x082E93D5
FORMS = ('cornerstone', 'wellspring', 'hearthflame')
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCES = (
    ('c4bbd1ff78e68e4177a451232bc40bf61e65a8201f7570a9c48540b3202b4b78',
     '9ad9687005ccb098987c61fdabfe622d77d9ff86e2595bd38a9c352c2f2d9ca8',
     '976086c31a36134482df57eefc4521001492da2188bb6de474ab8a0f4b60ad6b',
     'bed1187b3ba6fb8f3b2c5c09ab11f127f93c0dd0e7c36d5345fc8b454f9dd0c0'),
    ('04e77738216319b89c1ae52d5861a05fd49abe32fd88c3dd2477194deca1f20f',
     'd51de71671d82621f9c89a64d6a6e181a567aa5789140bd8ef7b747c3bd90fd9',
     '0aca86f6cd463cafe46722acb52898b32476ffdd3f58dfa3c2ef1ca58a45e6f6',
     '338184c6ea2ce43f4b7f3526fda1fd7fdefd3eac2520f2ee9579613bb12a0fd8'),
    ('26d3790be0bcece41c5d2ce5b3168c998459cfb30abbba974f4ec8536a55f430',
     '0c7f19a30ee9c00e96f156f1ea046f307c6030ca505d0eb10b78bfbf9cd2f3d8',
     '9c6605b78b1b70564b48b61e2d75fc258232726fc6b3f2419decae31becb16a5',
     '497912721c9037d57c1c2bcdcf1af75379eb728252f1196fb23ef811b3f6d959'),
)
RAW_HASHES = (
    ('dbd4c7f47992f5e0bbdaee4a3a99a7e53526bf2fec5d91a1c9b1191ced140fe7',
     '72187bc8211112e18617ccaf8b26a5dc67422ed37bc7cec1a95ed11e1efdf503',
     '49ae5d7f5b0135292b21b6bc1eba084f3d14b8dd6825177783f8fc18088d7dcf',
     '8daf803f9ca4a5ed67b1f7eb8b76d9ece3910b02be9ff6289cc78ef280b2d810'),
    ('fd47670f88a8ab2351c030e0634cf3f64efa45fc33c4f8438e3036e434eaa14c',
     'f35eeb2d7128c4905b475be1ec350ba94f5067541308aa318b46f50f32bb0c63',
     '64089e415f740681c192d27889d7962a01c9335a71cd16b886cbfa71b38c4cb1',
     '34e6504fe74dad33c20be1bd22f773cb1df5c3a9af7b72d01a65ef1cd3ad2b94'),
    ('0761e87d6336fe57125113f8001b1881a1f1228077cb5152ca8cb003e86c7732',
     '7c47f4c95adae2e75662b695d8649574468b29bffd6355cee7e2fe04f1309e90',
     'c5cd6cc1580e61124d87e6231d4f665e0892d6b0c87f32ce267173969f3343ff',
     '083591b471b87d213f0b569014d0181e62c2c980a60977467c30e9d0af670d43'),
)
MAGIC = b'OGERART1'
PARTS = (*BEFORE, 'lookup', 'decompress', 'data')
DIRECTORY = struct.Struct('<5I')
CHUNK_SIZE = 128
PART_COUNT = 2048 // CHUNK_SIZE
STREAM = struct.Struct('<' + str(PART_COUNT) + 'I')
ROW = struct.Struct('<4I')


def assets():
    root, _, provenance = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    out = []
    for form, source, expected in zip(FORMS, SOURCES, RAW_HASHES):
        data = []
        for filename, fingerprint in zip(FILES, source):
            path = f'graphics/pokemon/ogerpon/{form}/{filename}'
            raw = gen9_assets._read_source(root, path, fingerprint, provenance)
            if filename.endswith('.png'):
                pixels, _ = decode_indexed_png(raw)
                if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
                    raise RomError('Ogerpon mask battle geometry differs')
                data.append(encode_4bpp_tiles(pixels))
            else:
                data.append(gen9_assets._palette(raw).ljust(32, b'\0'))
        if tuple(sha256(blob).hexdigest() for blob in data) != expected:
            raise RomError('Ogerpon mask decoded assets differ')
        out.append(tuple(data))
    return tuple(out)


def _lookup(data):
    # Use the actual party record before gBattleMons holds the switch-in.
    return _assemble([
        ('h', 0xB500), ('ldr', 3, masks.SPECIES), ('h', 0x4299), ('b', 1, 'none'),
        ('h', 0x210C, 0x2200), *_call(GET_MON_DATA),
        ('ldr', 1, min(masks.MASKS)), ('h', 0x1A40, 0x2802), ('b', 8, 'none'),
        ('h', 0x2100 | ROW.size, 0x4348), ('ldr', 1, data), ('h', 0x1840, 0xBD00),
        ('label', 'none'), ('h', 0x2000, 0xBD00), ('label', 'call'), ('h', 0x4718),
    ])


def _decompress(loader=LZ_WORK_RAM):
    # Each descriptor points to the independently allocated tiles. The existing
    # animation expects two identical frames for this one-frame front asset.
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x000D, 0x0016, 0x2700 | PART_COUNT),
        ('label', 'chunk'), ('h', 0x6820, 0x0029), *_call(loader),
        ('h', 0x3404, 0x2100 | CHUNK_SIZE, 0x186D, 0x3F01), ('b', 1, 'chunk'),
        ('h', 0x2E00), ('b', 0, 'done'),
        ('h', 0x0028, 0x2280, 0x0112, 0x1AA9), *_call(MEMCPY),
        ('label', 'done'), ('h', 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _seed(lookup):
    # The stock loader has already rejected the transformed-species path.
    # Its last local word at sp+0x20 is unused by the native routine.
    return _assemble([
        ('h', 0x9A03, 0x210B, 0x0020), *_call(GET_MON_DATA),
        ('h', 0xB401, 0x0001, 0x0020), *_call(lookup),
        ('h', 0x0003, 0xBC01, 0x9308), *_jump(GBA_BASE + SEED + 10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _dispatch(decompress, *, palette_only=False):
    skip_picture = [('h', 0x2800), ('b', 0, 'native_sprite')] if palette_only else []
    return _assemble([
        ('h', 0x6879, 0x9803, 0x2800), ('b', 1, 'native_sprite'),
        ('h', 0x9808, 0x2800), ('b', 0, 'native_sprite'),
        ('h', 0x9A07, 0x2A00), ('b', 0, 'back'), ('h', 0x6800), ('b', 14, 'load'),
        ('label', 'back'), ('h', 0x6840),
        ('label', 'load'), *skip_picture, *_call(decompress), ('b', 14, 'palette'),
        ('label', 'native_sprite'), ('h', 0x0033, 0x9A04, 0x9806, 0x9F05), ('bl', 'call7'),
        ('label', 'palette'), ('h', 0x0032, 0x0021, 0x9804), *_call(NATIVE_PALETTE),
        ('h', 0x9B03, 0x2B00), ('b', 1, 'done'), ('h', 0x9B08, 0x2B00), ('b', 0, 'done'),
        ('ldr', 1, GBA_BASE + 0x130), ('h', 0x6809),
        ('ldr', 2, 8 * masks.SPECIES), ('h', 0x5889, 0x4288), ('b', 1, 'shiny'),
        ('h', 0x6898), ('b', 14, 'done'), ('label', 'shiny'), ('h', 0x68D8),
        ('label', 'done'), *_jump(GBA_BASE + DISPATCH + 26),
        ('label', 'call'), ('h', 0x4718), ('label', 'call7'), ('h', 0x4738),
    ])


def _programs(address):
    return {
        SEED: _seed(address['lookup']) + MAGIC + DIRECTORY.pack(*(address[key] for key in PARTS)),
        DISPATCH: _dispatch(address['decompress']),
        'lookup': _lookup(address['data']),
        'decompress': _decompress(),
    }


def _allocated_stream(rom, allocations, pointer, size):
    if pointer & 1 and size == CHUNK_SIZE:
        from . import native_fragmented_battle_art as fragments
        stream = fragments.read_stream(rom, allocations, pointer)
    else:
        at = pointer - GBA_BASE
        if at & 3 or at not in allocations:
            raise RomError('Battle art stream lacks an aligned allocation')
        stream = rom.read(at, allocations[at] - at)
    decoded = lz77_decompress(stream, max_output_size=size)
    if len(decoded) != size:
        raise RomError('Battle art stream size differs')
    return decoded


def _allocated_picture(rom, allocations, pointer):
    at = pointer - GBA_BASE
    if at & 3 or allocations.get(at) != at + STREAM.size:
        raise RomError('Battle art part list lacks an aligned allocation')
    entries = STREAM.unpack(rom.read(at, STREAM.size))
    if all(entries):
        return b''.join(_allocated_stream(rom, allocations, entry, CHUNK_SIZE) for entry in entries)
    if not entries[0]:
        raise RomError('Grouped battle art must start with a stream')
    from . import native_fragmented_battle_art as fragments
    fragments.approved_loader(rom, require_grouped=True)
    # The previous LZ stream already fills its following continuation slots.
    starts = [i for i, entry in enumerate(entries) if entry]
    groups = list(zip(starts, starts[1:] + [PART_COUNT]))
    if any(end - start not in (1, 2, 4) for start, end in groups):
        raise RomError('Grouped battle art has an unsupported stream width')
    return b''.join(_allocated_stream(rom, allocations, entries[start], (end - start) * CHUNK_SIZE)
                    for start, end in groups)


def _paired_art(rom, allocations, row_pointer):
    """Read an alternate form's pictures and preselected normal/shiny palettes."""
    at = row_pointer - GBA_BASE
    if at & 3 or allocations.get(at) != at + 2 * ROW.size:
        raise RomError('Alternate battle art rows lack an aligned allocation')
    normal = ROW.unpack(rom.read(at, ROW.size))
    shiny = ROW.unpack(rom.read(at + ROW.size, ROW.size))
    front, back, palette, repeated_palette = normal
    shiny_palette = shiny[2]
    if palette != repeated_palette or shiny != (front, back, shiny_palette, shiny_palette):
        raise RomError('Alternate battle palettes do not match their form rows')
    return (_allocated_picture(rom, allocations, front),
            _allocated_picture(rom, allocations, back),
            _allocated_stream(rom, allocations, palette, 32),
            _allocated_stream(rom, allocations, shiny_palette, 32))


def _seed_selector(actual, expected, fallback):
    size = len(_seed(fallback))
    offset = expected[:size].index(struct.pack('<I', fallback | 1))
    selector = struct.unpack_from('<I', actual, offset)[0] & ~1
    if actual != _seed(selector) + expected[size:]:
        raise RomError('Shared battle art selector changes the native seed')
    return selector


def selector(rom, addresses):
    expected = _programs(addresses)[SEED]
    return _seed_selector(rom.read(addresses[SEED] - GBA_BASE, len(expected)), expected, addresses['lookup'])


def picture_parts(raw, runs):
    if sum(runs) != PART_COUNT or any(count not in (1, 2, 4) for count in runs):
        raise RomError('Battle art groups must cover exactly one native picture')
    offset = 0
    parts = []
    for count in runs:
        end = offset + count * CHUNK_SIZE
        parts.append(raw[offset:end])
        offset = end
    if len(raw) != offset:
        raise RomError('Grouped battle art picture size differs')
    return tuple(parts)


def place_paired_art(project, profiles, selector_size, *, use_fragments=False, reuse_streams=None, tile_runs=None):
    """Allocate compressed pictures and adjacent normal/shiny rows inside a transaction."""
    from . import native_fragmented_battle_art as fragments

    rom = project.rom
    front_runs, back_runs = tile_runs or ((1,) * PART_COUNT,) * 2
    profiles = [(picture_parts(front, front_runs), picture_parts(back, back_runs), normal, shiny)
                for front, back, normal, shiny in profiles]
    pictures = tuple(dict.fromkeys(picture for front, back, _, _ in profiles for picture in (front, back)))
    raw_tiles = dict.fromkeys(tile for picture in pictures for tile in picture)
    raw_palettes = dict.fromkeys(raw for _, _, normal, shiny in profiles for raw in (normal, shiny))
    streams = {raw: lz77_compress(raw) for raw in (*raw_tiles, *raw_palettes)}
    row_size = 2 * ROW.size
    sizes = {raw: len(blob) for raw, blob in streams.items()}
    addresses = dict(reuse_streams or ())
    allocations = dict(rom.allocations)
    for raw, pointer in addresses.items():
        if raw not in sizes or _allocated_stream(rom, allocations, pointer, len(raw)) != raw:
            raise RomError('Existing alternate battle asset differs from the requested pixels or palette')
        del sizes[raw]
    sizes.update(dict.fromkeys(pictures, STREAM.size))
    sizes.update({'rows': len(profiles) * row_size, 'selector': selector_size})
    pools = sorted([(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges)
    segmented = {}
    if use_fragments or tile_runs is not None:
        fragments.install(project, grouped=any(count > 1 for count in (*front_runs, *back_runs)))
    if use_fragments:
        slots = [offset for a, b in _holes(pools, rom.allocations) if b-a <= 40
                 for offset in range((a+3) & ~3, b-fragments.NODE.size+1, fragments.NODE.size)]
        for raw in sorted((tile for tile in raw_tiles if tile in sizes and len(tile) == CHUNK_SIZE),
                          key=sizes.get, reverse=True):
            count = (sizes[raw] + 7) // 8
            if count <= len(slots):
                segmented[raw] = fragments.write_stream(rom, streams[raw], slots[:count])
                del slots[:count]
                del sizes[raw]
    placements = _pack([{'key': key, 'start': 0, 'end': size}
                        for key, size in sorted(sizes.items(), key=lambda item: -item[1])],
                       _holes(pools, rom.allocations))
    if placements is None:
        raise RomError('Approved space cannot fit the complete alternate battle art profiles')
    for spec, start in placements:
        key = spec['key']
        if key == 'rows':
            for index in range(len(profiles)):
                rom.allocate(row_size, 4, at=start + index * row_size)
        else:
            rom.allocate(spec['end'], 4, at=start)
        addresses[key] = GBA_BASE + start
    for raw, stream in streams.items():
        if raw not in segmented and raw not in (reuse_streams or ()):
            rom.write(addresses[raw] - GBA_BASE, stream)
    addresses.update(segmented)
    for picture in pictures:
        pointers = [pointer for tile in picture
                    for pointer in (addresses[tile], *((0,) * (len(tile) // CHUNK_SIZE - 1)))]
        rom.write(addresses[picture] - GBA_BASE, STREAM.pack(*pointers))
    rows = addresses['rows']
    for index, profile in enumerate(profiles):
        front, back, normal, shiny = (addresses[raw] for raw in profile)
        rom.write(rows-GBA_BASE+index*row_size,
                  ROW.pack(front, back, normal, normal) + ROW.pack(front, back, shiny, shiny))
    fragment_bytes = sum((len(streams[raw]) + 7) // 8 * fragments.NODE.size for raw in segmented)
    return {'rows': rows, 'selector': addresses['selector'], 'art_bytes': sum(sizes.values()) + fragment_bytes,
            'fragmented_streams': len(segmented)}


def _validate_selectors(rom, address, selected):
    from . import native_bloodmoon_ursaluna_art as bloodmoon
    from . import native_paldean_wooper_art as wooper
    from . import native_gimmighoul_roaming_art as roaming
    from . import native_mega_baxcalibur_art as baxcalibur
    from . import native_mega_garchomp_z_art as mega_z
    from . import native_mega_profile_art as mega_profile
    from . import native_mega_raichu_art as mega_raichu
    from . import native_mega_tatsugiri_art as mega_tatsugiri
    from . import native_terapagos_art as terapagos
    from . import native_terapagos_stellar_art as stellar
    from . import native_oinkologne_art as female, native_palafin_hero_art as hero_art
    from . import native_squawkabilly_art as squawk, native_tauros_form_art as tauros, native_tatsugiri_pose_art as pose
    from . import native_rare_evolution_art as evolution

    address['selection'] = selected
    profiles = lru_cache(maxsize=1)(mega_profile.mega._owner)
    providers = {'female': female._owner, 'squawk': squawk._owner, 'tauros': tauros._owner,
                 'tatsugiri': pose._owner, 'maushold': partial(evolution.owner, species=evolution.MAUSHOLD),
                 'dudunsparce': partial(evolution.owner, species=evolution.DUDUNSPARCE),
                 'roaming_gimmighoul': roaming.owner, 'bloodmoon_ursaluna': bloodmoon.owner,
                 'paldean_wooper': wooper.owner,
                 'mega_baxcalibur': baxcalibur.owner,
                 'mega_raichu': partial(mega_raichu.owner, profiles=profiles),
                 'mega_tatsugiri': mega_tatsugiri.owner, 'terapagos': terapagos.owner,
                 'terapagos_stellar': stellar.owner,
                 **{f"mega_{profile['name']}_z": partial(mega_z.owner, item=item)
                    for item, profile in mega_z.PROFILES.items()},
                 **{f"mega_{profile['name']}": partial(mega_profile.owner, species=species, profiles=profiles)
                    for species, profile in mega_profile.PROFILES.items()}}
    while selected != address['lookup']:
        for name, provider in providers.items():
            result = provider(rom, selected)
            if result is not None:
                address[f'{name}_selector'] = selected
                selected, address[f'{name}_rows'] = result
                del providers[name]
                break
        else:
            address['palafin_hero_rows'] = hero_art._validate_selector(rom, selected, address['lookup'])
            break


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items())
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES)
            or rom.read(0x130, 4) != rom.read(0x6E77C, 4)
            or rom.read(0x134, 4) != rom.read(0x6E790, 4)):
        raise RomError('Ogerpon mask art requires the verified native battle sprite loader')
    masks._owner(rom)


def _entry_hook(site, address):
    return hook(address - GBA_BASE) + b'\xC0\x46' * ((len(BEFORE[site]) - 8) // 2)


@rom_proof
def _owner(rom):
    _native(rom)
    start = rom.pointer(SEED + 4) - 1
    directory = start + len(_seed(0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Ogerpon mask art runtime directory differs')
    address = dict(zip(PARTS, DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))))
    if address[SEED] != GBA_BASE + start or len(set(address.values())) != len(PARTS):
        raise RomError('Ogerpon mask art runtime addresses differ')
    for key, code in _programs(address).items():
        at = address[key] - GBA_BASE
        if key == DISPATCH:
            palettes = _dispatch(address['decompress'], palette_only=True)
            if (at, at + len(palettes)) in rom.allocations and rom.read(at, len(palettes)) == palettes:
                address['palette_only'] = True
                continue
        if at & 3 or (at, at + len(code)) not in rom.allocations:
            raise RomError(f'Ogerpon mask art runtime differs at {key}')
        actual = rom.read(at, len(code))
        if key == 'decompress' and actual != code:
            from . import native_fragmented_battle_art as fragments
            address['fragment_loader'] = fragments.approved_loader(rom, actual)
            continue
        if actual != code:
            if key != SEED:
                raise RomError(f'Ogerpon mask art runtime differs at {key}')
            _validate_selectors(rom, address, _seed_selector(actual, code, address['lookup']))
    if address.get('squawk_rows') and not address.get('palette_only'):
        raise RomError('Palette-only forms require native picture fallback')
    data = address['data'] - GBA_BASE
    if (data, data + len(FORMS) * ROW.size) not in rom.allocations:
        raise RomError('Ogerpon mask art table ownership differs')
    allocation_ends = dict(rom.allocations)
    for i, expected in enumerate(RAW_HASHES):
        front, back, normal, shiny = ROW.unpack(rom.read(data + i * ROW.size, ROW.size))
        pictures = [_allocated_picture(rom, allocation_ends, pointer) for pointer in (front, back)]
        pictures.extend(_allocated_stream(rom, allocation_ends, pointer, 32) for pointer in (normal, shiny))
        if tuple(sha256(blob).hexdigest() for blob in pictures) != expected:
            raise RomError('Ogerpon installed mask art differs from the pinned assets')
    for site, before in BEFORE.items():
        if rom.read(site, len(before)) != _entry_hook(site, address[site]):
            raise RomError('Ogerpon mask art native hook differs')
    return address


def install_palette_fallback(project):
    rom = project.rom
    address = _owner(rom)
    if address.get('palette_only'):
        return address[DISPATCH]
    previous = address[DISPATCH] - GBA_BASE
    old = _dispatch(address['decompress'])
    payload = _dispatch(address['decompress'], palette_only=True)
    directory = address[SEED] - GBA_BASE + len(_seed(0)) + len(MAGIC)
    cell = directory + 4 * PARTS.index(DISPATCH)
    with rom.transaction('Preserve native sprites for forms with separate battle palettes'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(DISPATCH, _entry_hook(DISPATCH, GBA_BASE + at))
        rom.write_pointer(cell, at)
        # Only retire the old entry once both canonical pointers have moved.
        if all(struct.pack('<I', GBA_BASE + previous + bit) not in rom.data for bit in (0, 1)):
            rom.release(previous, previous + len(old))
        _owner(rom)
    return GBA_BASE + at


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items())):
        raise RomError('Ogerpon mask art requires the original battle art hook bytes')
    for site, raw in BEFORE.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Native Ogerpon held-mask battle art')


def validate(project):
    rom = project.rom
    try:
        if any(rom.read(site, len(raw)) != raw for site, raw in BEFORE.items()):
            _owner(rom)
        return []
    except (RomError, ValueError, struct.error, IndexError) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _native(rom)
    if any(rom.read(site, len(raw)) != raw for site, raw in BEFORE.items()):
        raise RomError('Ogerpon mask art requires untouched native battle art hooks')
    def parts(raw):
        return tuple(raw[i:i + CHUNK_SIZE] for i in range(0, len(raw), CHUNK_SIZE))

    rows = [(parts(front), parts(back), normal, shiny) for front, back, normal, shiny in assets()]
    lists = tuple(key for front, back, _, _ in rows for key in (front, back))
    chunks = dict.fromkeys(raw for group in lists for raw in group)
    chunks.update(dict.fromkeys(raw for _, _, normal, shiny in rows for raw in (normal, shiny)))
    streams = {raw: lz77_compress(raw) for raw in chunks}
    sizes = {key: len(code) for key, code in _programs(dict.fromkeys(PARTS, 0)).items()}
    sizes['data'] = len(FORMS) * ROW.size
    sizes.update(dict.fromkeys(lists, STREAM.size))
    sizes.update({raw: len(stream) for raw, stream in streams.items()})
    with rom.transaction('Load native battle sprites for Ogerpon ordinary held masks'):
        pools = [(start, end) for start, end, _ in rom.free_ranges] + rom.recycled_ranges
        owners = [{'key': key, 'start': 0, 'end': sizes[key]}
                  for key in sorted(sizes, key=sizes.get, reverse=True)]
        plan = _pack(owners, _holes(sorted(pools), rom.allocations))
        if plan is None:
            raise RomError('No approved space fits the complete Ogerpon mask battle art')
        address = {owner['key']: GBA_BASE + rom.allocate(owner['end'], 4, at=at)
                   for owner, at in plan}
        for key, code in _programs(address).items():
            rom.write(address[key] - GBA_BASE, code)
        for raw, stream in streams.items():
            rom.write(address[raw] - GBA_BASE, stream)
        for key in lists:
            rom.write(address[key] - GBA_BASE, STREAM.pack(*(address[raw] for raw in key)))
        data = b''.join(ROW.pack(*(address[key] for key in row)) for row in rows)
        rom.write(address['data'] - GBA_BASE, data)
        for site in BEFORE:
            rom.write(site, _entry_hook(site, address[site]))
        _owner(rom)
    return {'forms': list(FORMS), 'items': list(masks.MASKS), 'bytes': sum(sizes.values()),
            'art_allocations': len(streams), 'largest_art_allocation': max(map(len, streams.values())),
            'extra_ram': 0}
