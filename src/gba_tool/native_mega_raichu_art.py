"""Select native battle pictures for the two stone-dependent Mega Raichu profiles."""

from hashlib import sha256
import struct

from . import gen9_assets, native_mega_feraligatr as mega, native_ogerpon_mask_art as art
from . import native_ogerpon_mask_summary as summary, native_saved_form_art as saved
from .item_numbering import current_id
from .native_mega_battle_art import selector_code
from .native_mega_profile_art import _load_assets
from .rom import GBA_BASE, RomError


SPECIES = 26
GEOMETRY = ('67030000', '66080000')
KEY = 'mega_raichu_rows'
MAGIC = b'RAIMEGA1'
DIRECTORY = struct.Struct('<8s3I')
PROFILES = {
    1174: {
        'name': 'raichu_x', 'shifts': (0, -3),
        'source': (
            '0decb0c1e70f1247a0818ab3ffa206f84b9bce212d41d40bda4ccb8406400da5',
            '1f79a0ce02e5be6afac4d094f4af8ee4c58aac9441d2ec529861aaf164da67a2',
            '2d8e5bdd5d9e3a613dcd3acd16bbd7cc2d673caf130a96b173b6ea3cba982ecd',
            '7ca8aa82260425f7263b440b076d47ef8e8d7e0a0aa4a74d5cc1781c61f643fa',
        ),
        'decoded': (
            '7dceed35d9d8d7aeadc534bfe6636be5e05fd5faf37abab19904aeae430d3024',
            '10f83437f39e45ed767002941154991936eb2017ec9763954a06001dbb72eb94',
            '6871c9d07a78d5557cd4d8b3e87653ce341cc9cd3f27b22cf041d7447180f1f8',
            'be9e83653a3f04c78ca44f0a5c4443ef217dda89d712ce640da56ce5ec63f2f9',
        ),
    },
    1175: {
        'name': 'raichu_y', 'shifts': (1, -2),
        'source': (
            'fff0b14a5d86cb5500280d8622d14dc2a4917c43977a1065f2f09afd6aeebbbb',
            '382e617da21b8b3e8eb2f399fd589cd585a7a1313f7185064b5873fc3e0b5152',
            '8cc48a3490310980ffbf60f223c16244be9537031f2c55f9edefe3830d1ebaf6',
            '1ba3ae693eadf56e17d8d53f7d8b805a4216e67aade1c84dfb90f3cfaba409ef',
        ),
        'decoded': (
            '1c0bdb8dc8f2f9af05affbaeeac77681d3c90553de8d63c9318c6b66de7ac192',
            'cef3f9328bdb6e1f3c5ffd70494bd061175ba1279985a48917ae2042012e02cd',
            'f4a4590360bfa4b213fb319da65b816dd264b829cef26312f37ddea5f6752bea',
            '84051fbbcb69e2dd6d290904c0b110538656299aa6d67d7f099ecaa888b91fed',
        ),
    },
}
STONE_Y = 1175


def assets(stone):
    profile = PROFILES[stone]
    root = gen9_assets.ROOT / 'references/ue56-extra-battle-art/graphics/pokemon/raichu'
    return _load_assets(root / ('mega_' + profile['name'][-1]), profile)


def _party(rom, profiles):
    addresses = profiles(rom)
    geometry = tuple(rom.read(rom.pointer(ref) + SPECIES * 4, 4).hex() for ref in (0x2DC78, 0xA5E8C))
    if geometry != GEOMETRY or any(profile['name'] + '_text' not in addresses for profile in PROFILES.values()):
        raise RomError('Mega Raichu artwork needs its native dual-stone profiles and battle anchors')
    return addresses['party']


def _program(fallback, rows, party, stone_y):
    code = selector_code(SPECIES, fallback, rows, party, profile_stone=stone_y)
    return code + DIRECTORY.pack(MAGIC, fallback, rows, party)


def owner(rom, selector, *, profiles=mega._owner):
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if start & 3 or end is None or end - start <= DIRECTORY.size:
        return None
    marker, fallback, rows, party = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        return None
    if (_party(rom, profiles) != party or
            rom.read(start, end - start) != _program(fallback, rows, party, current_id(rom, STONE_Y))):
        raise RomError('Mega Raichu artwork needs its verified native selector')
    for index, profile in enumerate(PROFILES.values()):
        pictures = art._paired_art(rom, allocations, rows + index * 2 * art.ROW.size)
        if tuple(sha256(raw).hexdigest() for raw in pictures) != profile['decoded']:
            raise RomError('Installed Mega Raichu artwork does not match its pinned profile')
    return fallback, rows


def install(project):
    rom = project.rom
    owned = art._owner(rom)
    if KEY in owned:
        raise RomError('Mega Raichu artwork is already installed')
    previous = summary._programs(rom)
    summary._owner(rom)
    fallback = art.selector(rom, owned)
    party = _party(rom, mega._owner)
    stone_y = current_id(rom, STONE_Y)
    pictures = tuple(assets(stone) for stone in PROFILES)
    reuse = {}
    for picture in pictures:
        reuse.update(saved._resident(project, owned, SPECIES, picture))
    with rom.transaction('Show Mega Raichu X and Y in the native battle renderer'):
        placed = art.place_paired_art(project, pictures, len(_program(fallback, GBA_BASE, party, stone_y)),
                                     use_fragments=True, reuse_streams=reuse)
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, _program(fallback, rows, party, stone_y))
        rom.write(owned[art.SEED] - GBA_BASE, art._seed(selector))
        if art._owner(rom).get(KEY) != rows:
            raise RomError('Mega Raichu artwork did not reach the native battle renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
