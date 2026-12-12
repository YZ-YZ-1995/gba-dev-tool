"""Load paired battle art for species with one saved alternate form."""

from hashlib import sha256
import struct

from . import gen9_assets, native_ogerpon_mask_art as art
from . import native_ogerpon_mask_summary as summary
from .resources import decode_4bpp_tiles, decode_indexed_png, encode_4bpp_tiles
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


# Preserve the format already used in saved Maushold and Dudunsparce builds.
MAGIC = b'EVOLART1'
DIRECTORY = struct.Struct('<8s4I')


def assets(paths, fingerprints, expected):
    root, _, provenance = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    data = []
    for path, digest in zip(paths, fingerprints, strict=True):
        raw = gen9_assets._read_source(root, path, digest, provenance)
        if path.endswith('.png'):
            pixels, _ = decode_indexed_png(raw)
            if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
                raise RomError('Saved form battle sprite dimensions differ')
            data.append(encode_4bpp_tiles(pixels))
        else:
            data.append(gen9_assets._palette(raw).ljust(32, b'\0'))
    if tuple(sha256(raw).hexdigest() for raw in data) != expected:
        raise RomError('Saved form visual evidence differs')
    return tuple(data)


def move_picture(picture, y_offset):
    if not y_offset:
        return picture
    pixels = decode_4bpp_tiles(picture, 64, 64)
    clipped = pixels[-y_offset:] if y_offset > 0 else pixels[:-y_offset]
    if any(any(row) for row in clipped):
        raise RomError('The battle offset would clip visible pixels from a saved form')
    blank = (0,) * 64
    return encode_4bpp_tiles([pixels[y - y_offset] if 0 <= y - y_offset < 64 else blank for y in range(64)])


def _program(species, fallback, rows, tag):
    # Use the permanent record's original PID and original trainer ID for shininess.
    code = _assemble([
        ('ldr', 3, species), ('h', 0x4299), ('b', 1, 'fallback'),
        ('h', 0xB510, 0x0004), *_call(tag), ('h', 0x2801), ('b', 1, 'ordinary'),
        ('ldr', 0, rows), ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'selected'), ('h', 0x3010), ('label', 'selected'), ('h', 0xBD10),
        ('label', 'ordinary'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E), ('ldr', 1, species),
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])
    return code + DIRECTORY.pack(MAGIC, species, fallback, rows, tag)


def owner(rom, selector, *, species, tag_reader, expected):
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if start & 3 or end is None or end-start <= DIRECTORY.size:
        return None
    marker, recorded_species, fallback, rows, tag = DIRECTORY.unpack(rom.read(end-DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC or recorded_species != species:
        return None
    if rom.read(start, end-start) != _program(species, fallback, rows, tag) or tag_reader(rom) != tag:
        raise RomError('Saved form art requires its exact form tag reader')
    decoded = art._paired_art(rom, allocations, rows)
    if tuple(sha256(raw).hexdigest() for raw in decoded) != expected:
        raise RomError('Installed saved form art differs')
    return fallback, rows


def _resident(project, owned, species, profile):
    rom = project.rom
    allocations = dict(rom.allocations)
    reuse = {}
    for kind, raw in zip(('normal_palette', 'shiny_palette'), profile[2:]):
        asset = project.resources._asset(species, kind)
        at = asset['offset']
        if at in allocations and asset['decoded'] == raw:
            reuse[raw] = GBA_BASE + at
    # The transparent tile stream is rooted in the installed mask pictures.
    zero = bytes(art.CHUNK_SIZE)
    if not any(picture[i:i + art.CHUNK_SIZE] == zero for picture in profile[:2]
               for i in range(0, len(picture), art.CHUNK_SIZE)):
        return reuse
    first_picture = art.ROW.unpack(rom.read(owned['data']-GBA_BASE, art.ROW.size))[0]
    entries = art.STREAM.unpack(rom.read(first_picture-GBA_BASE, art.STREAM.size))
    for pointer in entries:
        if art._allocated_stream(rom, allocations, pointer, art.CHUNK_SIZE) == zero:
            reuse[zero] = pointer
            break
    return reuse


def install(project, *, species, key, tag, profile, description):
    rom = project.rom
    owned = art._owner(rom)
    if not tag or key in owned:
        raise RomError('Install the native permanent form before its alternate battle art')
    summary._owner(rom)
    previous = summary._programs(rom)
    fallback = art.selector(rom, owned)
    with rom.transaction(description):
        placed = art.place_paired_art(project, (profile,), len(_program(species, fallback, GBA_BASE, tag)),
                                      reuse_streams=_resident(project, owned, species, profile))
        selector, rows = placed['selector'], placed['rows']
        rom.write(selector-GBA_BASE, _program(species, fallback, rows, tag))
        rom.write(owned[art.SEED]-GBA_BASE, art._seed(selector))
        if art._owner(rom).get(key) != rows:
            raise RomError('Saved form pictures did not reach the native renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
