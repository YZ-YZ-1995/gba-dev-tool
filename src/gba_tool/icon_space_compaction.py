"""Repack reviewed Gen 9 allocations to make room for one static icon."""

from bisect import bisect_right
from heapq import merge

from .rom import GBA_BASE, MAX_ROM_SIZE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes, _pack
from .word_scan import suffix_sites, uses_word_index


HOLE = (0xBE7484, 0xBE7684)
EMPTY = tuple(start + 4 * i for start, count in (
    (0xBE18A0, 1), (0xBE218C, 4), (0xBE335C, 4), (0xBE4574, 2),
    (0xBE4E4C, 10), (0xBE5750, 7), (0xBE6018, 19), (0xBE6498, 2),
    (0xBE6910, 19), (0xBE7208, 19), (0xBE75CC, 33),
) for i in range(count))
# Original allocations and every pointer word into them, including mirrors.
OWNERS = (
    (0xBE7484, '057d0c390e5f030b10430c020d660879056e0ce2044937ff', (0x17A1AA8,)),
    (0xBE749C, '0725028503040c9f030b016307d70966056e01a1024b0e0d0d14030b0cd90e5f37ff', (0x17A19FC,)),
    (0xBE74C0, '0f4d03a50fe205833b0e240b2503790c1b0f0b014a030b0ce6087937ff', (0x1D03F74,)),
    (0xBE74E0, '03a50bc219e505c2046d05843b07070314110c05a5030b03c30fa704f30cd903c337ff', (0x1D03FA8,)),
    (0xBE7504, '0f7107170464046d05843b0f7e0bed056e0bf503790c1b0579090c370d7a099410a10bed110c05a50c210ba937ff', (0x1D03F14,)),
    (0xBE7540, '0f71057d0ecf0bb3075103790c1b3b01bd0ce20449110c05a5030b0cd9046d37ff', (0x1D03F5C,)),
    (0xBE7564, '1020000000324f1042d65e9c6f00fe7b4208342daf20005e4e7c394725ca35046f46d252000000', (0xF47AF4,)),
    (0xBE758C, '1020000000324fb5055a0adf0600fe7b4208e854a53c006c6d0a6d4725ca35046f46d252000000', (0xF2B0E4,)),
    (0xBE75B4, '220097013002170219021700e401ca02eb03ffff', (0x1D489BC, 0x1D60430, 0x1D893C8)),
    (0xBE7650, '0f240b030f5d030b0dae01d8046d05843b0ce20bdb110c05a5030b0c7c036d37ff', (0x1D03F60,)),
    (0xBE7674, '09d2074a053c0cd9034d016307d7096637ff', (0xF41364, 0xF413BC, 0xF41860, 0xF4188C, 0xF41B78)),
)


def _references(data, spans):
    """Find unaligned literal addresses through all six GBA ROM mirrors."""
    spans = sorted(spans)
    starts = [a for a, _ in spans]
    prefixes = {prefix for start, end in spans
                for prefix in range(max(0, start) >> 16, ((min(MAX_ROM_SIZE, end) - 1) >> 16) + 1)}

    def high_byte_sites(high):
        at = 2
        needle = bytes((high,))
        while (at := data.find(needle, at + 1)) >= 0:
            yield at - 3

    for high in range(8, 14):
        suffixes = [(high << 8) | (prefix & 255) for prefix in prefixes if prefix >> 8 == high % 2]
        # Widely scattered targets are cheaper to scan one high byte at a time.
        if len(suffixes) > 16 and not uses_word_index(data):
            positions = high_byte_sites(high)
        else:
            positions = merge(*(suffix_sites(data, suffix) for suffix in suffixes))
        for site in positions:
            value = int.from_bytes(data[site:site + 4], 'little')
            target = (value - GBA_BASE) & 0x1FFFFFF
            index = bisect_right(starts, target) - 1
            if index >= 0 and target < spans[index][1]:
                yield site, value


def prepare(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Icon compaction requires the verified source ROM')
    empty = [(at, at + 3) for at in EMPTY]
    owners = [{'start': start, 'end': start + len(bytes.fromhex(payload)),
               'payload': bytes.fromhex(payload), 'references': refs}
              for start, payload, refs in OWNERS]
    spans = empty + [(o['start'], o['end']) for o in owners]
    if any(span not in rom.allocations for span in spans):
        raise RomError('Reviewed icon compaction allocation is missing')
    if any(rom.read(a, b - a) != b'\0\0\xff' for a, b in empty):
        raise RomError('Reviewed empty learnset differs')
    if any(rom.read(o['start'], len(o['payload'])) != o['payload'] for o in owners):
        raise RomError('Reviewed live payload differs')
    expected = {ref: GBA_BASE + o['start'] for o in owners for ref in o['references']}
    if dict(_references(rom.data, spans)) != expected:
        raise RomError('Unreviewed pointer into icon compaction allocation')
    if any(not rom._writable(ref, ref + 4) for ref in expected):
        raise RomError('Reviewed pointer is outside writable regions')
    pools = sorted([(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges)
    if not any(a <= HOLE[0] and HOLE[1] <= b for a, b in pools):
        raise RomError('Icon reservation is outside recycled ownership')
    removed = set(spans)
    fixed = [span for span in rom.allocations if span not in removed] + [HOLE]
    bins = _holes(pools, fixed)
    placements = _pack(sorted(owners, key=lambda o: o['start'] - o['end']), bins)
    if placements is None:
        raise RomError('Reviewed live payloads do not fit around an icon')
    return empty, placements


def apply(project):
    rom = project.rom
    empty, placements = prepare(project)
    with rom.transaction('Compact reviewed Gen 9 allocations for an icon'):
        for start, end in empty:
            rom.release(start, end)
        for owner, _ in placements:
            rom.release(owner['start'], owner['end'])
        for owner, target in placements:
            rom.allocate(len(owner['payload']), at=target)
            rom.write(target, owner['payload'])
        for owner, target in placements:
            for at in owner['references']:
                rom.write_pointer(at, target)
            if rom.read(target, len(owner['payload'])) != owner['payload']:
                raise RomError('Icon compaction changed a live payload')
        if rom.read(HOLE[0], HOLE[1] - HOLE[0]) != b'\xff' * (HOLE[1] - HOLE[0]):
            raise RomError('Icon reservation is not empty')
    return {'hole': HOLE, 'moved': [(o['start'], target) for o, target in placements]}
