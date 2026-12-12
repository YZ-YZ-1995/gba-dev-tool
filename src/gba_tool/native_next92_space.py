"""Register reviewed FF tail spans for the next92 build."""

from hashlib import sha256

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


NEXT91 = '90139402cf83b302e5d35275993a858b341056a202a7195f3a498ed58f7627a9'
SPANS = (
    (0x1F82980, 0x1F82B38), (0x1F8580C, 0x1F859C8), (0x1F9591C, 0x1F95AF0),
    (0x1F983FC, 0x1F985F0), (0x1FA3DF0, 0x1FA3FF0), (0x1FB8F1C, 0x1FB90EC),
    (0x1FB9300, 0x1FB94F0), (0x1FB9F34, 0x1FBA0EC), (0x1FC9024, 0x1FC91F0),
    (0x1FCC508, 0x1FCC6C0), (0x1FF1A24, 0x1FF1BF0),
)
EVIDENCE = (
    'FF fill in verified stock and next91. No overlapping owner, incoming Game Pak '
    'literal at any alignment or mirror, or encoded ARM/Thumb direct branch target. '
    'See the space reservations in the next92 release-install.json.'
)


def approve(project):
    rom = project.rom
    image = rom.data
    if rom.sha256 != VERIFIED_SHA256 or sha256(image).hexdigest() != NEXT91:
        raise RomError('Next92 ROM space requires the exact next91 baseline')
    owners = [*rom.regions, *rom.free_ranges, *rom.allocations, *rom.recycled_ranges]
    for start, end in SPANS:
        fill = b'\xff' * (end - start)
        if image[start:end] != fill or rom.source[start:end] != fill:
            raise RomError(f'Next92 ROM space changed at {start:#x}')
        if any(start < b and a < end for a, b, *_ in owners):
            raise RomError(f'Next92 ROM space overlaps an existing owner at {start:#x}')
    for start, end in SPANS:
        project.approve_free(start, end, EVIDENCE)
    return {'bytes': sum(end - start for start, end in SPANS), 'ranges': SPANS}
