"""Select Hero Palafin's battle art using its existing party-slot form bit."""

from hashlib import sha256
import struct

from . import gen9_assets, native_ogerpon_mask_art as art, native_zero_to_hero as hero
from .resources import decode_indexed_png, encode_4bpp_tiles, lz77_compress
from .rom import GBA_BASE, RomError
from .table_compaction import _holes, _pack
from .wind_abilities import _assemble


FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE_HASHES = (
    '368399be7cd487820f37f27dd9775acb29be157ad6c22bc47217bf2c4d63b7a5',
    'a6ed73e25226ec679ab5ba783182ff22f3f9d324d3dd805bd747f5aa740038c2',
    '5039ab44e74fbdc9acd81b8f8ac54d85f83465ff8bbfbb80fbedd82d720dafa0',
    '78dfc1995033f3b7e7f8a42e656173d37140edd7da1f77d36e5e0f3a04e349ce',
)
DECODED_HASHES = (
    'b53fbc991a14305168f5dd74d1840d5ffdef8cb38a6393b81eadd57b6e13674f',
    'b7d8f713a8bf5c1190a8b5f41b3c208a5ca4949bfbfbf914fe728768676c11cb',
    'dc9717c854eed1b2dc7a582b9bcf1bddadc5535dc56b43c07cef4de0a718ec37',
    '1c3200408ac0301f44246cf53ee45b4401194eb10d4f6c93f89f1b6aa9fa3fd3',
)


def assets():
    root, _, provenance = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    decoded = []
    for name, digest in zip(FILES, SOURCE_HASHES):
        raw = gen9_assets._read_source(root, f'graphics/pokemon/palafin/hero/{name}', digest, provenance)
        if name.endswith('.png'):
            pixels, _ = decode_indexed_png(raw)
            if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
                raise RomError('Hero Palafin battle geometry differs')
            decoded.append(encode_4bpp_tiles(pixels))
        else:
            decoded.append(gen9_assets._palette(raw).ljust(32, b'\0'))
    if tuple(sha256(data).hexdigest() for data in decoded) != DECODED_HASHES:
        raise RomError('Hero Palafin decoded battle art differs')
    return tuple(decoded)


def _selector(ogerpon, rows):
    # r0 is the real party record; r1 is its original species.
    return _assemble([
        ('ldr', 3, hero.SPECIES), ('h', 0x4299), ('b', 0, 'palafin'),
        ('ldr', 3, ogerpon | 1), ('h', 0x4718),
        ('label', 'palafin'), ('h', 0xB510, 0x0004),
        ('ldr', 2, hero.BATTLE), ('h', 0x6812, 0x2A00), ('b', 0, 'none'),
        ('ldr', 3, hero.STATE), ('h', 0x5AD2),
        ('ldr', 3, hero.PLAYER), ('h', 0x4298), ('b', 3, 'none'),
        ('ldr', 1, hero.ENEMY), ('h', 0x4288), ('b', 3, 'offset'),
        ('h', 0x000B, 0x0992),
        ('label', 'offset'), ('h', 0x1AC0), ('ldr', 1, 6 * 100),
        ('h', 0x4288), ('b', 2, 'none'),
        ('label', 'slot'), ('h', 0x2800), ('b', 0, 'form'),
        ('h', 0x2864), ('b', 3, 'none'),
        ('h', 0x3864, 0x0852), ('b', 14, 'slot'),
        ('label', 'form'), ('h', 0x07D2), ('b', 0, 'none'),
        # The native palette test uses the same unencrypted PID and OT ID.
        ('ldr', 0, rows), ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051,
                              0x0409, 0x0C09, 0x2907),
        ('b', 8, 'selected'), ('h', 0x3000 | art.ROW.size),
        ('label', 'selected'), ('h', 0xBD10),
        ('label', 'none'), ('h', 0x2000, 0xBD10),
    ])


def _validate_selector(rom, selector, ogerpon):
    hero._owner(rom)
    allocations = dict(rom.allocations)
    prototype = _selector(ogerpon, GBA_BASE)
    at = selector - GBA_BASE
    if at & 3 or allocations.get(at) != at + len(prototype):
        raise RomError('Hero Palafin selector allocation differs')
    content = rom.read(at, len(prototype))
    row_pointer = struct.unpack_from('<I', content, prototype.index(struct.pack('<I', GBA_BASE)))[0]
    if content != _selector(ogerpon, row_pointer):
        raise RomError('Hero Palafin battle selector differs')
    decoded = art._paired_art(rom, allocations, row_pointer)
    if tuple(sha256(data).hexdigest() for data in decoded) != DECODED_HASHES:
        raise RomError('Hero Palafin installed art differs')
    return row_pointer


def install(project):
    rom = project.rom
    address = art._owner(rom)
    hero._owner(rom)
    seed = address[art.SEED] - GBA_BASE
    lookup = address['lookup']
    original = art._seed(lookup)
    if rom.read(seed, len(original)) != original:
        raise RomError('The shared battle art seed already has another selector')
    front, back, normal, shiny = assets()
    pictures = [tuple(data[i:i + art.CHUNK_SIZE] for i in range(0, len(data), art.CHUNK_SIZE))
                for data in (front, back)]
    streams = {part: lz77_compress(part) for part in dict.fromkeys((*pictures[0], *pictures[1], normal, shiny))}
    sizes = {'selector': len(_selector(lookup, GBA_BASE)), 'rows': 2 * art.ROW.size,
             'front': art.STREAM.size, 'back': art.STREAM.size}
    sizes.update({part: len(stream) for part, stream in streams.items()})
    pools = sorted([(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges)
    payloads = [{'key': key, 'start': 0, 'end': size}
                for key, size in sorted(sizes.items(), key=lambda entry: entry[1], reverse=True)]
    plan = _pack(payloads, _holes(pools, rom.allocations))
    if plan is None:
        raise RomError('Approved space cannot fit Hero Palafin battle art')
    with rom.transaction('Show Hero Palafin on return in the original battle sprite loader'):
        at = {row['key']: rom.allocate(row['end'], 4, at=start) for row, start in plan}
        for part, stream in streams.items():
            rom.write(at[part], stream)
        for key, picture in zip(('front', 'back'), pictures):
            rom.write(at[key], art.STREAM.pack(*(GBA_BASE + at[part] for part in picture)))
        f, b, n, s = (GBA_BASE + at[key] for key in ('front', 'back', normal, shiny))
        rom.write(at['rows'], art.ROW.pack(f, b, n, n) + art.ROW.pack(f, b, s, s))
        rom.write(at['selector'], _selector(lookup, GBA_BASE + at['rows']))
        rom.write(seed, art._seed(GBA_BASE + at['selector']))
        art._owner(rom)
    return {'species': hero.SPECIES, 'bytes': sum(sizes.values()), 'storage_added': 0}
