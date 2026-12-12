"""Load separate battle art for the existing stone-specific Mega Z forms."""

from hashlib import sha256
import struct

from . import gen9_assets, native_champions_mega as mega
from . import native_ogerpon_mask_art as art, native_ogerpon_mask_summary as summary
from .item_numbering import current_id
from .native_mega_feraligatr import MEGA
from .native_mega_profile_art import FILES
from .native_saved_form_art import _resident, move_picture
from .resources import decode_indexed_png, encode_4bpp_tiles
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


STONE = 1182
BASE, SPECIES, _, _ = mega.FORMS[STONE]
MAGIC = b'MEGAGZ01'
DIRECTORY = struct.Struct('<8sII')
KEY = 'mega_garchomp_z_rows'
SOURCE = (
    '8bb8f8df14a0a11ea589865633b363e67a73570d7d41e2d96ba25f324734bb65',
    '6305f64ffc6bf397567cfa81c69055ee629e639a6c1c1a6ae0aa8d5be8388d6d',
    '444c01783407bea6df27e91000992cd3d00d1d65616ce0f2999a886b06380c51',
    'e12a1d2102f57a6d0154ade6ac6f177b910a00dfd3dcf65a203b0db5af8b0250',
)
DECODED = (
    'a61fed093320c6e46df96729df97654b45d24d64cca70b6c5ac598c5dbc3a3ba',
    '937f5c8203a9333032d07340f4236618cda12109c2ae6ed9d5a73138856cc59f',
    '6843648b4f65d25970d57446e6a2f389ff83e2d7cef4b465c57e3dac8fb0c3a1',
    'b202319c245963617ab571452016aece67d465d864e4e3f537316fb973529c74',
)
PROFILES = {
    1181: {
        'name': 'absol', 'magic': b'MEGAAZ01', 'shifts': (-1, 0),
        'geometry': ('45020000', '64010000'),
        'source': (
            'bc3c866af6706bc94af1dcaca339758b91d20f0c8f5b31bb9bdfe1b958f7b640',
            '8c916108c68ce58fa8664f37dd73195d80f056c6ea2293c80d7ce386bb787155',
            '536663f9b6fcc110e99a7542265cc30bf9c73afafd301c514519fe447dc67f4a',
            '2147173992334d0ba8ded361ff68bd37e002d6652b70b3a4903fe167edd5e131',
        ),
        'decoded': (
            '5b563804f06b75707c1c036d3acaee892b9215addc145799570674e25c4c11ed',
            '8902c061c7ab6e7f776bb940ff8843044477ba72df2fe7678decf69d979319e5',
            '3ab85701a48f4d2207ed13d850fd1950928680ea1b8b2f91fb1fc6aa9f2e2e02',
            'c3f9b9d51fa04bcd3b8bffede2ccc5ea16e1c4a7f2f73632b3184f078270e07b',
        ),
    },
    STONE: {'name': 'garchomp', 'magic': MAGIC, 'source': SOURCE, 'decoded': DECODED, 'shifts': (0, 0)},
    1183: {
        'name': 'lucario', 'magic': b'MEGALZ01', 'shifts': (0, 0),
        'geometry': ('45000000', '64020000'),
        'source': (
            '5ddc5c113d5d21a9d02ca51f3b0fdad05e8af5883a368b05ce1537cd1420404c',
            'a389c148ce825ebfcfa949da23a9421e1614f84d14128f71e06e7d5a5583aed2',
            '97f8abc83ba44933389ac1094894dd9a923556b33248e441f84292779d8f3654',
            '07ce9b9444c4916c12a1af0870243b6b2c5132b36c3f6f66ccad162df7efda17',
        ),
        'decoded': (
            '7584fabde21896c92d166eeb5a5def520dee96567602fc680fe5b98b040c9f83',
            'fded723a7e17ede684b14229e78d3b2530a74662b4fa91b33ddbe3375f339fcd',
            'd612d42964c7d9d520751bf6e75668aa847809860d3720ec0622718fce4fc0b7',
            'c1b08a0d173137c2b64bf250443975bb9b3acba52107a4db8041a21c2d4f9375',
        ),
    },
}


def assets(item=STONE):
    profile = PROFILES[item]
    root = gen9_assets.ROOT / 'references/ue56-extra-battle-art/graphics/pokemon' / profile['name'] / 'mega_z'
    blocks = tuple((root / name).read_bytes() for name in FILES)
    if tuple(sha256(block).hexdigest() for block in blocks) != profile['source']:
        raise RomError('Pinned Mega Z artwork differs')
    pictures = (move_picture(encode_4bpp_tiles(decode_indexed_png(block)[0]), shift)
                for block, shift in zip(blocks[:2], profile['shifts'], strict=True))
    data = (*pictures, *(gen9_assets._palette(block).ljust(32, b'\0') for block in blocks[2:]))
    if tuple(sha256(raw).hexdigest() for raw in data) != profile['decoded']:
        raise RomError('Decoded Mega Z artwork differs')
    return data


def _program(fallback, rows, stone=STONE, *, species=SPECIES, magic=MAGIC):
    # The renderer passes the real party record after the native Mega commit.
    return _assemble([
        ('ldr', 3, species), ('h', 0x4299), ('b', 1, 'fallback'),
        ('ldr', 3, MEGA), ('h', 0x681B, 0x2B00), ('b', 0, 'fallback'),
        ('h', 0xB510, 0x0004, 0x210C, 0x2200), *_call(mega.GET_MON_DATA),
        ('ldr', 1, stone), ('h', 0x4288), ('b', 1, 'restore'), ('ldr', 0, rows),
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'selected'), ('h', 0x3010), ('label', 'selected'), ('h', 0xBD10),
        ('label', 'restore'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E), ('ldr', 1, species),
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ]) + DIRECTORY.pack(magic, fallback, rows)


def _description(rom, item=STONE):
    locations, _ = mega._owner(rom)
    key = mega.TEXT_PARTS[item]
    start = locations[key] - GBA_BASE
    before = mega.programs(locations, mega.V2_ITEMS if 'lucario_text' in locations else mega.V1_ITEMS)[key]
    return start, mega.art_description(key, before)


def _geometry(rom, item, species):
    geometry = PROFILES[item].get('geometry')
    if geometry is None:
        return
    actual = tuple(rom.read(rom.pointer(reference) + 4 * species, 4) for reference in (0x2DC78, 0xA5E8C))
    if actual != tuple(bytes.fromhex(value) for value in geometry):
        raise RomError('Mega Z artwork requires its verified battle anchors')


def owner(rom, selector, *, item=STONE):
    from .item_panel_descriptions import matches_replacement

    profile = PROFILES[item]
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if end is None or end - start <= DIRECTORY.size:
        return None
    marker, fallback, rows = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != profile['magic']:
        return None
    _, species, _, _ = mega.FORMS[item]
    _geometry(rom, item, species)
    text, expected = _description(rom, item)
    program = _program(fallback, rows, current_id(rom, item), species=species, magic=profile['magic'])
    if (rom.read(start, end - start) != program
            or (rom.read(text, len(expected)) != expected
                and not matches_replacement(rom, current_id(rom, item), text, expected))):
        raise RomError('Mega Z sprite dispatch or stone description differs')
    decoded = art._paired_art(rom, allocations, rows)
    if tuple(sha256(raw).hexdigest() for raw in decoded) != profile['decoded']:
        raise RomError('Installed Mega Z art differs from the pinned asset')
    return fallback, rows


def install(project, item=STONE):
    profile = PROFILES[item]
    _, species, _, _ = mega.FORMS[item]
    rom = project.rom
    owned = art._owner(rom)
    key = f"mega_{profile['name']}_z_rows"
    if key in owned:
        raise RomError('Mega Z art is already installed')
    _geometry(rom, item, species)
    previous = summary._programs(rom)
    summary._owner(rom)
    fallback = art.selector(rom, owned)
    pictures = assets(item)
    stone = current_id(rom, item)
    text, description = _description(rom, item)

    def program(rows):
        return _program(fallback, rows, stone, species=species, magic=profile['magic'])

    with rom.transaction(f"Show stone-selected Mega {profile['name'].title()} Z artwork"):
        reuse = _resident(project, owned, species, pictures) if item == STONE else None
        placed = art.place_paired_art(project, (pictures,), len(program(GBA_BASE)),
                                      use_fragments=True, reuse_streams=reuse)
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, program(rows))
        rom.write(owned[art.SEED] - GBA_BASE, art._seed(selector))
        rom.write(text, description)
        if art._owner(rom).get(key) != rows:
            raise RomError('Mega Z art did not reach the native battle renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
