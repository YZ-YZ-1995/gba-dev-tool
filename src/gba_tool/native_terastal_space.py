"""Register the reviewed FF tail spans of the exact next89 build."""

from hashlib import sha256

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


NEXT89 = 'd928a6d71cc24909e2256eb0d4c72102b146bce6f070f2f623bfbac028e5edec'
SPANS = (
    (0x1F89BF8, 0x1F8A084), (0x1F987F8, 0x1F98B14), (0x1F97F0C, 0x1F98208),
    (0x1F9AD24, 0x1F9AFF4), (0x1FA2430, 0x1FA26F0), (0x1FD3694, 0x1FD3950),
    (0x1F83CE8, 0x1F83F84), (0x1FD2350, 0x1FD25E4), (0x1F9A044, 0x1F9A2C0),
    (0x1FBC39C, 0x1FBC5F0), (0x1FD56A0, 0x1FD58F0), (0x1FC8008, 0x1FC8258),
    (0x1F9A410, 0x1F9A648), (0x1F8B02C, 0x1F8B260), (0x1F919F8, 0x1F91C10),
)
EVIDENCE = (
    'Verified stock and next89 FF suffix. No incoming literal at any byte alignment '
    'via any Game Pak mirror, or encoded ARM/Thumb branch into these selected spans.'
)


def approve(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or sha256(rom.data).hexdigest() != NEXT89:
        raise RomError('Terastallization space requires the exact next89 baseline')
    owners = [*rom.regions, *rom.free_ranges, *rom.allocations, *rom.recycled_ranges]
    if any(start < b and a < end for start, end in SPANS for a, b, *_ in owners):
        raise RomError('Terastallization space overlaps an existing ROM owner')
    for start, end in SPANS:
        project.approve_free(start, end, EVIDENCE)
    return {'bytes': sum(end - start for start, end in SPANS), 'ranges': SPANS}
