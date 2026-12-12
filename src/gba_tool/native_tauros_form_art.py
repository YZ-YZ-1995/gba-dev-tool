"""Draw the three saved Paldean Tauros breeds through the shared battle loader."""

from hashlib import sha256
import struct

from . import gen9_assets
from . import native_ogerpon_mask_art as art, native_tauros_form as form
from .resources import decode_indexed_png, encode_4bpp_tiles
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
BREEDS = ('combat', 'blaze', 'aqua')
SOURCE_HASHES = (
    ('b2c42f662461759b280d1a45c7e255829b4a56e85e25d7b8656b031b00abde15',
     'ff63f771d2e91437642cc168223fba13c49728c6aa982ad83b9e615b6938a758',
     '0dedac29f8717dce0c967d062fb13f2db2b345cafa06e77e0644f61a83c170cc',
     '8dc3ba8c765a5b680e7295aca3049694b46b62933b9d7848b7d382a8702e1551'),
    ('73728a697e23bcbdab484e03e3267ff363109c98e6691e94e0d67b988c7fbc31',
     '96b9a1413ecac4f9a3fcf1d16e64ce49550f51e52dedb66b9feaf62264a8e830',
     'ed805b2f47be8f8aba4b249dcd3d222ded61526d94ce3a1a0e4fec27ab1cf963',
     '39363638e423115978955957cd76ba9470e565c4d7192ed886e8fa02012a3a0f'),
    ('bc9f8c7a96b181e72209ebf9f62d026b64b0e8edb725ee52cf8906db77cd91b3',
     '7458ab098db763461557ff1c057b3b8de671cc344bc5efa2a1dcd1b74392160a',
     'a3396d37987a6688a3e4062413cf8d05f7569bcf060cc71896a946951fcefe65',
     'e313973c164dbc7106c897c02730940b790ec4a3e56733ed1cad6afcdb7b9087'),
)
DECODED = (
    ('3348f20a64ee684e2d44c92354fe1b204b77bd34095ec80fef59e68bfe3cbacd',
     '0286e36e005c8f7c4e711b19128d389fa4fb8570177a4c1c193cf1c2a90c7e0d',
     '0d6db0363f894e61de817b3c21bd09d7637dfdf07437198ab152b63ba41a0f68',
     '7fb77b9b2192d9417648572527942e169dba95589fa201649f42fff1cd56ade9'),
    ('b13b077684c8804479061bbc69c795e004190a0150a46ab3c431f91ad8995ea1',
     '635bba63b2bd9562bcb950a8a93d2c52691ded3eeb538dc39a43b28ff5312040',
     'e91c4e9923a4d4634e25599f339ce394206fa3c09cba3741514a289439f9afd5',
     '5ac856f4f945c2b8135bd0cf2c08b68d1ae8d035104ca4a454cc7f1b7dbd104b'),
    ('b636f219cefd6cb2285b5aad896f5cdc6096cea433007f03674cf1cd57916263',
     'eac8437391762435eb083008cc143f92cea33d4a9ffe20fd69aecccb46d75f32',
     '1c1feb77dc3a4059616124074d0b918798b4c99dbcf16652613c86416a645b5a',
     'e87572904b5f7fcb37f5f01108ddfbccaee68d3bf54fee203563148b7b0089aa'),
)
MAGIC = b'TAURART1'
DIRECTORY = struct.Struct('<8sIII')


def assets():
    root = gen9_assets.ROOT / 'references/ue56-extra-battle-art/graphics/pokemon/tauros'
    profiles = []
    for name, fingerprints, expected in zip(BREEDS, SOURCE_HASHES, DECODED):
        profile = []
        for filename, digest in zip(FILES, fingerprints):
            raw = (root / f'paldea_{name}' / filename).read_bytes()
            if sha256(raw).hexdigest() != digest:
                raise RomError('Pinned Paldean Tauros battle art differs')
            if filename.endswith('.png'):
                pixels, _ = decode_indexed_png(raw)
                if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
                    raise RomError('Paldean Tauros battle geometry differs')
                profile.append(encode_4bpp_tiles(pixels))
            else:
                profile.append(gen9_assets._palette(raw).ljust(32, b'\0'))
        if tuple(sha256(blob).hexdigest() for blob in profile) != expected:
            raise RomError('Paldean Tauros decoded battle art differs')
        profiles.append(tuple(profile))
    return tuple(profiles)


def _program(fallback, rows, tag):
    # The stock record decides both the saved breed and the normal shiny bit.
    code = _assemble([
        ('h', 0x2900 | form.SPECIES), ('b', 1, 'fallback'),
        ('h', 0xB510, 0x0004), *_call(tag), ('h', 0x2800), ('b', 0, 'ordinary'),
        ('h', 0x3801, 0x0140), ('ldr', 1, rows), ('h', 0x1840),
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'selected'), ('h', 0x3010), ('label', 'selected'), ('h', 0xBD10),
        ('label', 'ordinary'), ('h', 0x0020, 0x2100 | form.SPECIES, 0xBC10, 0xBC08, 0x469E),
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])
    return code + DIRECTORY.pack(MAGIC, fallback, rows, tag)


def _owner(rom, selector):
    at = selector - GBA_BASE
    allocations = dict(rom.allocations)
    end = allocations.get(at)
    if at & 3 or end is None or end - at <= DIRECTORY.size:
        return None
    marker, fallback, rows, tag = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        return None
    if rom.read(at, end - at) != _program(fallback, rows, tag) or form.routes(rom).get('tag') != tag:
        raise RomError('Paldean Tauros art selector differs from the saved breed reader')
    for index, hashes in enumerate(DECODED):
        decoded = art._paired_art(rom, allocations, rows + index * 2 * art.ROW.size)
        if tuple(sha256(blob).hexdigest() for blob in decoded) != hashes:
            raise RomError('Installed Paldean Tauros battle graphics differ')
    return fallback, rows


def install(project, *, use_fragments=False):
    rom = project.rom
    owned = art._owner(rom)
    tag = form.routes(rom).get('tag')
    if not tag or owned.get('tauros_rows'):
        raise RomError('Install the exact Paldean Tauros breed mechanics first')
    fallback = art.selector(rom, owned)
    with rom.transaction('Draw all three Paldean Tauros breeds in the native battle graphics'):
        addresses = art.place_paired_art(project, assets(), len(_program(fallback, GBA_BASE, tag)),
                                         use_fragments=use_fragments)
        rows = addresses['rows']
        selector = addresses['selector']
        rom.write(selector-GBA_BASE, _program(fallback, rows, tag))
        rom.write(owned[art.SEED]-GBA_BASE, art._seed(selector))
        if art._owner(rom).get('tauros_rows') != rows:
            raise RomError('Paldean Tauros art did not reach the battle renderer')
    return {'breeds': list(BREEDS), **addresses}
