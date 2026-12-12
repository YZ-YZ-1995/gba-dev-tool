"""Select pinned plumage palettes while reusing Squawkabilly's native pictures."""

from hashlib import sha256
import struct

from . import gen9_assets, native_squawkabilly_plumage as form
from .dragonize import _allocate_best
from .resources import lz77_compress
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble


COLORS = ('blue', 'yellow', 'white')
FILES = ('normal.pal', 'shiny.pal')
SOURCE_HASHES = (
    ('c772cd5e358c6641646416ee593920692504b4c3b4054e72ff69fcd4a9d85224',
     '4bd5276ea30aa9a5cbc93f847ed5cb60a3305377bb1ab3c01f3483713ff9f6ef'),
    ('c2ff0df5aaf29f85fb8110cba246d99b976222925686d3db51871fd297ba877e',
     '7eb2905bcfd2045badb66124ae287784e7214e39ad8f4334937747efac83541c'),
    ('51cc0f7dce9331029d9f9f389c710d8252255f51dedc63a790717cc77a094fea',
     'c7eb3f098d71f064c4165d677c3bd066a6472ca6edae36da4ecac7ce1888bc8f'),
)
PALETTE_HASHES = (
    '1c67e9675919ff213387c7e874ebd25bfbc04a0efd2fa7e31ab3a2d8616fb182',
    '52f2875eccba91de1d5ceb7d632662b6340baae645b7bbff57547af87a2e1ce3',
    '1eb9a1a4d0316f2a7b5685009557552fcd3a6efe5a46daa98595c72ecd1e7637',
    '75f764f1a1b299b149066e92387dc6907e28c733f57375b20f43c68afadae485',
    '83c1cdbbefba81e6a4c93dc3b7fa2e9ef6d10218ddcdfb73906f046ec62b15c8',
    '410eb3d9ebea1f9c17f97579d6331f494b92baaff7bd8d02079cfb3d2a22e16e',
)
TRAILER = struct.Struct('<8s2I')
MAGIC = b'SQWART1\0'
GROUPS_MAGIC = b'SQWART2\0'


def palettes():
    root, _, provenance = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    decoded = tuple(gen9_assets._palette(gen9_assets._read_source(
        root, f'graphics/pokemon/squawkabilly/{color}/{name}', digest, provenance)).ljust(32, b'\0')
        for color, hashes in zip(COLORS, SOURCE_HASHES) for name, digest in zip(FILES, hashes))
    if tuple(sha256(raw).hexdigest() for raw in decoded) != PALETTE_HASHES:
        raise RomError('Squawkabilly decoded palettes differ')
    return decoded


def selector(fallback, rows):
    # The caller supplies the true party record and rendered species; keep its PID/OT shiny rule.
    return _assemble([
        ('ldr', 3, form.SPECIES), ('h', 0x4299), ('b', 1, 'fallback'),
        ('h', 0x8802 | (form.STORAGE // 2 << 6)), ('ldr', 3, form.TAG + 1),
        ('h', 0x1AD2, 0x2A02), ('b', 8, 'fallback'),
        ('h', 0xB410, 0x0152), ('ldr', 4, rows), ('h', 0x18A4, 0x6803, 0x6842,
          0x4053, 0x0C1A, 0x4053, 0x041B, 0x0C1B, 0x2B07), ('b', 8, 'selected'),
        ('h', 0x3410), ('label', 'selected'), ('h', 0x0020, 0xBC10, 0x4770),
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
    ])


def _green_palettes(rom):
    # These native roots are also checked by the shared battle art owner.
    return tuple(GBA_BASE + rom.pointer(rom.pointer(root) + 8 * form.SPECIES) for root in (0x130, 0x134))


def _owner(rom, address):
    """Validate the exact selector and palette-only rows, and return its fallback and row addresses."""
    from . import native_ogerpon_mask_art as art

    at = address - GBA_BASE
    size = len(selector(0, 0))
    if not 0 <= at <= len(rom.data) - size - TRAILER.size:
        return None
    magic, fallback, rows = TRAILER.unpack(rom.read(at + size, TRAILER.size))
    if magic not in (MAGIC, GROUPS_MAGIC):
        return None
    allocations = dict(rom.allocations)
    if (at % 4 or allocations.get(at) != at + size + TRAILER.size
            or fallback % 4 or not GBA_BASE <= fallback < GBA_BASE + len(rom.data) or fallback == address
            or rom.read(at, size) != selector(fallback, rows)):
        raise RomError('Squawkabilly art selector differs')
    if not form.owner(rom):
        raise RomError('Squawkabilly art requires persistent plumage support')
    row_at = rows - GBA_BASE
    if row_at % 4 or allocations.get(row_at) != row_at + len(PALETTE_HASHES) * art.ROW.size:
        raise RomError('Squawkabilly palette rows lack an aligned allocation')
    canonical = {}
    if magic == GROUPS_MAGIC:
        yellow = [art.ROW.unpack(rom.read(row_at + index * art.ROW.size, art.ROW.size))[2] for index in (2, 3)]
        canonical = dict(zip((0, 1, 4, 5), (*_green_palettes(rom), *yellow), strict=True))
    for index, digest in enumerate(PALETTE_HASHES):
        front, back, palette, repeated = art.ROW.unpack(rom.read(row_at + index * art.ROW.size, art.ROW.size))
        if front or back or palette != repeated:
            raise RomError('Squawkabilly palette rows must reuse its native sheets')
        decoded = art._allocated_stream(rom, allocations, palette, 32)
        if index in canonical:
            if palette != canonical[index]:
                raise RomError('Squawkabilly legacy tag selects the wrong canonical palette')
        elif sha256(decoded).hexdigest() != digest:
            raise RomError('Squawkabilly installed palette differs')
    return fallback, rows


def _release_unused(rom, pointers):
    from .compressed_map_rows import _references

    allocations = dict(rom.allocations)
    starts = sorted({(pointer - GBA_BASE) & 0x1FFFFFF for pointer in pointers})
    if any(start not in allocations for start in starts):
        raise RomError('Cosmetic Squawkabilly asset is missing its original allocation')
    spans = [(start, allocations[start]) for start in starts]
    targets = {(value - GBA_BASE) & 0x1FFFFFF for _, value in _references(
        rom.data, [{'start': start, 'end': end} for start, end in spans])}
    retained, reclaimed = [], 0
    for start, end in spans:
        if any(start <= target < end for target in targets):
            retained.append((start, end))
        else:
            rom.release(start, end)
            reclaimed += end - start
    return {'reclaimed_bytes': reclaimed, 'retained': retained}


def install_groups(project):
    from . import native_ogerpon_mask_art as art

    rom = project.rom
    owned = art._owner(rom)
    selector_at = owned['squawk_selector'] - GBA_BASE
    directory = selector_at + len(selector(0, 0))
    if rom.read(directory, 8) != MAGIC:
        raise RomError('Canonical Squawkabilly palettes require the original plumage rows')
    row_at = owned['squawk_rows'] - GBA_BASE
    addresses = tuple(row_at + index * art.ROW.size for index in range(len(PALETTE_HASHES)))
    old = [art.ROW.unpack(rom.read(at, art.ROW.size))[2] for at in addresses]
    release = [old[index] for index in (0, 1, 4, 5)]
    with rom.transaction('Reuse two canonical Squawkabilly palettes for legacy tags'):
        for index, palette in zip((0, 1, 4, 5), (*_green_palettes(rom), *old[2:4]), strict=True):
            rom.write(addresses[index], art.ROW.pack(0, 0, palette, palette))
        rom.write(directory, GROUPS_MAGIC)
        _owner(rom, GBA_BASE + selector_at)
        recovery = _release_unused(rom, release)
    return {'rows': row_at, **recovery}


def install(project):
    from . import native_ogerpon_mask_art as art

    rom = project.rom
    if not form.owner(rom):
        raise RomError('Install Squawkabilly persistent plumage first')
    owned = art._owner(rom)
    if not owned.get('palette_only'):
        raise RomError('Install native battle picture fallback before the plumage palettes')
    seed = owned[art.SEED] - GBA_BASE
    fallback = art.selector(rom, owned)
    if owned.get('squawk_rows'):
        raise RomError('Squawkabilly art is already installed')

    with rom.transaction('Show saved Squawkabilly plumages with native battle pictures'):
        def allocate(data):
            start = _allocate_best(rom, len(data), 0, len(rom.data))
            rom.write(start, data)
            return GBA_BASE + start

        streams = [allocate(lz77_compress(raw)) for raw in palettes()]
        rows = allocate(b''.join(art.ROW.pack(0, 0, at, at) for at in streams))
        route = allocate(selector(fallback, rows) + TRAILER.pack(MAGIC, fallback, rows))
        rom.write(seed, art._seed(route))
        if art._owner(rom).get('squawk_rows') != rows:
            raise RomError('Squawkabilly art installation failed readback')
    return {'selector': route, 'rows': rows, 'fallback': fallback, 'shared_native_sheets': True}
