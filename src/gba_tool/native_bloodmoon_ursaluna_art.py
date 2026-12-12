"""Show saved Bloodmoon Ursaluna in the native battle and summary screens."""

from hashlib import sha256

from . import gen9_assets, native_saved_form_art as saved
from .resources import decode_indexed_png, encode_4bpp_tiles
from .rom import RomError


SPECIES = 1061
PATH = 'graphics/pokemon/ursaluna/bloodmoon'
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE = (
    '5442a75d5332cc1bd8221dd36d49ea5e078d5b0029e7b05eb6a2bd616af07623',
    '4249b1aa82580a9f434c2a954f5567e1ed27cfa3ff49ca0e55671389b884f665',
    '1aab63d9561591686073e3d06b8e4d9883128e9268fe60312cbde426c4e3dc4a',
    '236dac24cde1c7064a83b89cf8650bc05931eeba2d6826895063ddeeed966af9',
)
RENDERED = (
    'f884e1cae5b364fedd16c6874a2741d2be42b2b54e2e01b3ab52be78708ae4f9',
    '2e881a7a13e27200cc410422b6ff429e459c20ff6f119a248ee9a04c7d363965',
    '68c5718d9b007d1b5312c5ddc241af821a240f0aca6820d50d9566d90e9cc591',
    '55f2634c7ee0bac05214f0d18ffd7141ea8e4e122b8d701bf035dd7ddd868910',
)


def assets():
    root = gen9_assets.ROOT / 'references/ue56-extra-battle-art' / PATH
    files = tuple((root / name).read_bytes() for name in FILES)
    if tuple(sha256(data).hexdigest() for data in files) != SOURCE:
        raise RomError('Pinned Bloodmoon Ursaluna artwork differs')
    pictures = []
    # Move the back picture from its original 9px anchor to the stock 11px anchor.
    for data, shift in zip(files[:2], (0, -2), strict=True):
        pixels, _ = decode_indexed_png(data)
        if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
            raise RomError('Bloodmoon Ursaluna battle artwork must be 64 by 64 pixels')
        pictures.append(saved.move_picture(encode_4bpp_tiles(pixels), shift))
    palettes = tuple(gen9_assets._palette(data).ljust(32, b'\0') for data in files[2:])
    result = (*pictures, *palettes)
    if tuple(sha256(data).hexdigest() for data in result) != RENDERED:
        raise RomError('Decoded Bloodmoon Ursaluna artwork differs')
    return result


def tag(rom):
    from . import native_bloodmoon_ursaluna as bloodmoon

    return bloodmoon.routes(rom).get('tag')


def owner(rom, selector):
    return saved.owner(rom, selector, species=SPECIES, tag_reader=tag, expected=RENDERED)


def install(project):
    expected = (b'\x45\x00\x00\x00', b'\x64\x0b\x00\x00')
    geometry = tuple(project.rom.read(project.adapter.species_offset(key) + 4 * SPECIES, 4)
                     for key in ('front_coords', 'back_coords'))
    if geometry != expected:
        raise RomError('Bloodmoon Ursaluna needs the verified stock art anchors')
    return saved.install(project, species=SPECIES, key='bloodmoon_ursaluna_rows', tag=tag(project.rom),
                         profile=assets(), description='Show Bloodmoon Ursaluna in battle and summary')
