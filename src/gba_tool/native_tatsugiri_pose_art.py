"""Load the two saved alternate Tatsugiri poses in battle and summary."""

from hashlib import sha256
import struct

from . import gen9_assets, native_ogerpon_mask_art as art
from . import native_ogerpon_mask_summary as summary
from .native_commander import COMMANDER as SPECIES
from .resources import decode_indexed_png, encode_4bpp_tiles
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


POSES = ('droopy', 'stretchy')
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE = (
    ('222a94bb7f2b0257e2b65682616f3f50a45f3892eb0755a35a7614b22fe53580',
     '00a6326c0641a6afc32193bdb71810190a5ec03e5c38def3756ec1aef2b411d7',
     '160cd08d378e7c2ceba0c343edce304ccaf4961d0a667a2f0b516b1df1bc2a27',
     '26c8034040af8be40d30075aa9f46e0fd6c5e2db970b0f2babd9056fba3f67a6'),
    ('a3bbf81fdd5624408c49b004fc9e89ebb21606696d6fc3bc6cc36b7b8a6aaf38',
     '7b2c24557d905b09a0176c1d84092e0e03e96af755ba1f6bad9462068f60cd09',
     'fbd7e3f0e1bfa1faa7437c2b08cba55ecde291e31924c6b95aa15fb42a58c37e',
     '402367c53c1687f70a64b09197ddb8e700a48d25863be10e5e60bf38d90f757c'),
)
RAW = (
    ('f4471eba09b81b603b222f7bc8aa856a2b1d1208e100922cfbafad1c78653bf4',
     'a100f390ff7840be02e17dfad99de02c021b089c6813a3234d0d3c05a4654e43',
     '42671dce09c68e214c2b5471fdcea3079596ea01d16d53c5792d404212706725',
     '64c1b85614a3188458f7ff06f6d2e6ed1c5ea268ac08dd076f93be44779dab47'),
    ('dcc69a31c43bfaf14adb654ff22b183167579be5d2a04912f3240dffe3355a55',
     '17a55f46d4352ec894430f23a20516016a7b5f365b5e8eed3de1f10115a66980',
     '8f94b3e6d9e2bb4c8ef39564e76fd47aba3491b811e7348e80851ac949b5079b',
     '5e29308f2c0759856b0944982ed87ef8a36c1434835d6c8d359e861cfcbf1ab0'),
)
MAGIC = b'TATSART1'
DIRECTORY = struct.Struct('<8sIII')


def assets():
    root, _, provenance = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    profiles = []
    for pose, fingerprints, expected in zip(POSES, SOURCE, RAW):
        profile = []
        for name, digest in zip(FILES, fingerprints):
            raw = gen9_assets._read_source(root, f'graphics/pokemon/tatsugiri/{pose}/{name}', digest, provenance)
            if name.endswith('.png'):
                pixels, _ = decode_indexed_png(raw)
                if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
                    raise RomError('Tatsugiri battle pose picture dimensions differ')
                profile.append(encode_4bpp_tiles(pixels))
            else:
                profile.append(gen9_assets._palette(raw).ljust(32, b'\0'))
        if tuple(sha256(blob).hexdigest() for blob in profile) != expected:
            raise RomError('Tatsugiri decoded battle pose art differs')
        profiles.append(tuple(profile))
    return tuple(profiles)


def _program(fallback, rows, tag):
    # Use the permanent record while preserving the native PID/OT shiny test.
    code = _assemble([
        ('ldr', 3, SPECIES), ('h', 0x4299), ('b', 1, 'fallback'),
        ('h', 0xB510, 0x0004), *_call(tag), ('h', 0x2800), ('b', 0, 'ordinary'),
        ('h', 0x3801, 0x0140), ('ldr', 1, rows), ('h', 0x1840),
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'selected'), ('h', 0x3010), ('label', 'selected'), ('h', 0xBD10),
        ('label', 'ordinary'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E), ('ldr', 1, SPECIES),
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])
    return code + DIRECTORY.pack(MAGIC, fallback, rows, tag)


def _tag(rom):
    from . import native_tatsugiri_pose

    return native_tatsugiri_pose.routes(rom).get('tag')


def _owner(rom, selector):
    allocations = dict(rom.allocations)
    at = selector - GBA_BASE
    end = allocations.get(at)
    if at & 3 or end is None or end-at <= DIRECTORY.size:
        return None
    marker, fallback, rows, tag = DIRECTORY.unpack(rom.read(end-DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        return None
    if rom.read(at, end-at) != _program(fallback, rows, tag) or _tag(rom) != tag:
        raise RomError('Tatsugiri pose art requires its exact saved form selector')
    for index, expected in enumerate(RAW):
        decoded = art._paired_art(rom, allocations, rows + index * 2 * art.ROW.size)
        if tuple(sha256(blob).hexdigest() for blob in decoded) != expected:
            raise RomError('Installed Tatsugiri pose graphics differ')
    return fallback, rows


def install(project):
    rom = project.rom
    owned = art._owner(rom)
    tag = _tag(rom)
    if not tag or owned.get('tatsugiri_rows'):
        raise RomError('Install the native permanent Tatsugiri poses before their battle art')
    summary._owner(rom)
    previous = summary._programs(rom)
    fallback = art.selector(rom, owned)
    with rom.transaction('Show the two saved Tatsugiri poses in battle and summary'):
        placed = art.place_paired_art(project, assets(), len(_program(fallback, GBA_BASE, tag)))
        selector, rows = placed['selector'], placed['rows']
        rom.write(selector-GBA_BASE, _program(fallback, rows, tag))
        rom.write(owned[art.SEED]-GBA_BASE, art._seed(selector))
        if art._owner(rom).get('tatsugiri_rows') != rows:
            raise RomError('Tatsugiri pose art did not reach the native renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
