"""Build the next103 game variant with the native key-item editor."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import struct

from build_next101_modifier import (
    DONOR_ROM, DONOR_SHA, ITEM, ITEM_POINTER, ITEM_SIZE, modifier_patches, overlay, read_checked,
)
from release_tools import ARTIFACTS

from gba_tool.capacity import SPECIES_COUNT_LITERALS
from gba_tool.native_next103_species import FIRST_ID as STOCK_COUNT, MAX_NEW
from gba_tool.native_trainer_integrity import EXPECTED, TABLES
from gba_tool.project import atomic_write
from gba_tool.rom import GBA_BASE
from gba_tool.species_native_limits import LIMITS


RELEASE = ARTIFACTS / 'ue56-next103-development'
STANDARD = RELEASE / '究极绿宝石V5.5.1.gba'
OUTPUT = RELEASE / '究极绿宝石V5.5.1（next103）-含修改器.gba'
SPECIES_COUNT, *LAST_SPECIES = SPECIES_COUNT_LITERALS


def candidate(standard_path, sha):
    base = read_checked(Path(standard_path), sha)
    max_species = struct.unpack_from('<I', base, SPECIES_COUNT)[0] - 1
    # The native editor reads these live limits and the sprite/name headers.
    # Reject stale limits so the final new species can actually be selected.
    if (not STOCK_COUNT <= max_species < STOCK_COUNT + MAX_NEW
            or any(struct.unpack_from('<I', base, at)[0] != max_species for at in (*LIMITS, *LAST_SPECIES))):
        raise ValueError('next103 species count and native selector limits do not agree')

    donor = read_checked(DONOR_ROM, DONOR_SHA)
    patches = modifier_patches(base, donor)
    # The inserted item is inside the native trainer guard's XOR span.
    # None of the modifier's other patches participates in that checksum.
    cell, _, size, _ = next(row for row in TABLES if row[0] == 0x0D7490)
    start = struct.unpack_from('<I', base, cell)[0] - GBA_BASE
    item_table = struct.unpack_from('<I', base, ITEM_POINTER)[0] - GBA_BASE
    offset = item_table + ITEM_SIZE * ITEM
    if item_table != start or (start & 3) or offset + ITEM_SIZE > start + size:
        raise ValueError('The key item must be inside the trainer integrity span')
    _, before, after = next(patch for patch in patches if patch[0] == offset)
    (integrity,) = struct.unpack_from('<I', base, EXPECTED)
    for (old,), (new,) in zip(struct.iter_unpack('<I', before), struct.iter_unpack('<I', after), strict=True):
        integrity ^= old ^ new
    patches.append((EXPECTED, base[EXPECTED:EXPECTED + 4], struct.pack('<I', integrity)))
    return overlay(base, patches)


def build(standard_path, sha, output=OUTPUT):
    image = candidate(standard_path, sha)
    atomic_write(output, image)
    return sha256(image).hexdigest()


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('sha', help='Verified SHA-256 of the next103 standard ROM')
    parser.add_argument('--standard', type=Path, default=STANDARD)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(f'{args.output.resolve()}  {build(args.standard, args.sha, args.output)}')
