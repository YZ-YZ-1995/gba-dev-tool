"""Share the native masked-battle graphics loader for female Oinkologne."""

from hashlib import sha256
import struct

from . import native_ogerpon_mask_art as shared, native_oinkologne_form as form
from .resources import lz77_compress
from .rom import GBA_BASE, RomError
from .table_compaction import _holes, _pack


MAGIC = b'OINKART1'
DIRECTORY = struct.Struct('<8sII')
ART_KEYS = ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette')
ART_HASHES = (
    'a8cebc55dc0ad21bf262d2fdbc1db81fde63f03b11c07652bc798d1aabac9a24',
    'e511e09a9c8f1d22bf2fa8f50612bc2bd309401f0329cb84d305ffa4a4b24cb4',
    'da83f8d97876453d0518c2235648264d294bf3b0351a33a7ae0df44c71ade0b6',
    '8b214cf15ba708a24dcc28504677cfcb1faad7c84017474b53952865951f288d',
)


def _program(fallback, rows):
    return form._selector(fallback, rows) + DIRECTORY.pack(MAGIC, fallback, rows)


def _owner(rom, selector):
    allocations = dict(rom.allocations)
    at = selector - GBA_BASE
    end = allocations.get(at)
    if at & 3 or end is None or end - at <= DIRECTORY.size:
        return None
    tag, fallback, rows = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if tag != MAGIC:
        return None
    if rom.read(at, end - at) != _program(fallback, rows) or not form._owner(rom):
        raise RomError('Female Oinkologne graphics require their matching native form')
    decoded = shared._paired_art(rom, allocations, rows)
    if tuple(sha256(blob).hexdigest() for blob in decoded) != ART_HASHES:
        raise RomError('Female Oinkologne battle art differs from its pinned source')
    return fallback, rows


def active_selector(rom):
    return shared._owner(rom).get('female_selector')


def active_rows(rom):
    return shared._owner(rom).get('female_rows')


def install(project):
    rom = project.rom
    addresses = shared._owner(rom)
    if 'female_rows' in addresses or not form._owner(rom):
        raise RomError('Install the female Oinkologne form before its battle art')
    original = shared._programs(addresses)[shared.SEED]
    seed = addresses[shared.SEED] - GBA_BASE
    fallback = shared._seed_selector(rom.read(seed, len(original)), original, addresses['lookup'])
    assets = form.assets()
    front, back, normal, shiny = (assets[key] for key in ART_KEYS)
    pictures = {name: tuple(blob[i:i + shared.CHUNK_SIZE] for i in range(0, len(blob), shared.CHUNK_SIZE))
                for name, blob in (('front', front), ('back', back))}
    tiles = dict.fromkeys((*pictures['front'], *pictures['back'], normal, shiny))
    streams = {tile: lz77_compress(tile) for tile in tiles}
    sizes = {'code': len(_program(GBA_BASE, GBA_BASE + 4)),
             'rows': 2 * shared.ROW.size, 'front': shared.STREAM.size, 'back': shared.STREAM.size}
    sizes.update({tile: len(stream) for tile, stream in streams.items()})
    pools = sorted([(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges)
    payloads = [{'key': key, 'start': 0, 'end': size}
                for key, size in sorted(sizes.items(), key=lambda entry: entry[1], reverse=True)]
    plan = _pack(payloads, _holes(pools, rom.allocations))
    if plan is None:
        raise RomError('Approved space cannot fit the complete female Oinkologne battle art')
    with rom.transaction('Show female Oinkologne through the original battle graphics loader'):
        addresses = {row['key']: rom.allocate(row['end'], 4, at=start) for row, start in plan}
        for tile, stream in streams.items():
            rom.write(addresses[tile], stream)
        for name, tiles in pictures.items():
            rom.write(addresses[name], shared.STREAM.pack(*(GBA_BASE + addresses[tile] for tile in tiles)))
        front, back, normal, shiny = (GBA_BASE + addresses[key] for key in ('front', 'back', normal, shiny))
        row_at = addresses['rows']
        rom.write(row_at, shared.ROW.pack(front, back, normal, normal)
                            + shared.ROW.pack(front, back, shiny, shiny))
        selector = GBA_BASE + addresses['code']
        rom.write(addresses['code'], _program(fallback, GBA_BASE + row_at))
        rom.write(seed, shared._seed(selector))
        if active_selector(rom) != selector:
            raise RomError('Female Oinkologne battle art did not reach the native loader')
    return {'species': form.SPECIES, 'bytes': sum(sizes.values())}
