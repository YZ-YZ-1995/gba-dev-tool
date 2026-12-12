"""Format Bag quantities and berry numbers in their native list fields."""

import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump


# The item row, the toss/deposit counter and the sale counter all use the
# native decimal formatter. The key-item path skips the item-row counter.
SITES = (0x1AB628, 0x1ABC64, 0x1ABCCC)
BEFORE, AFTER = bytes.fromhex('0223'), bytes.fromhex('0323')
BERRY_HOOK = 0xFD7D4E
BERRY_BEFORE = bytes.fromhex('8439022302222348244e00f007f9')
BERRY_ALIASES = (9, 10, 14, 55)


def _berry_number_code():
    # Berry rows retain two-digit numbering. The high item IDs are outside the
    # original contiguous berry range and four of them duplicate existing berries.
    return _assemble([
        ('ldr', 2, 704), ('h', 0x1AA1, 0x2917), ('b', 8, 'aliases'),
        ('h', 0x312C), ('b', 14, 'format'),
        ('label', 'aliases'), ('h', 0x393A, 0x2903), ('b', 8, 'stock'),
        ('ldr', 2, int.from_bytes(bytes(BERRY_ALIASES), 'little')),
        ('h', 0x00C9, 0x40CA, 0x0611, 0x0E09), ('b', 14, 'format'),
        ('label', 'stock'), ('h', 0x1C21, 0x3984),
        ('label', 'format'), ('h', 0x2202, 0x2302),
        ('ldr', 0, 0x02021CC4), ('ldr', 6, 0x08008CC1), ('bl', 'decimal'),
        *_jump(GBA_BASE + BERRY_HOOK + len(BERRY_BEFORE)),
        ('label', 'decimal'), ('h', 0x4730),
    ])


def _berry_hook(target):
    return struct.pack('<3HI2H', 0x4B01, 0x4718, 0x46C0, target | 1, 0x46C0, 0x46C0)


def authorize(rom):
    originals = [(site, BEFORE) for site in SITES] + [(BERRY_HOOK, BERRY_BEFORE)]
    if rom.sha256 != VERIFIED_SHA256 or any(
            rom.source[site:site + len(data)] != data for site, data in originals):
        raise RomError('Bag counts require the verified native quantity renderers')
    for site, data in originals:
        end = site + len(data)
        if not rom._writable(site, end):
            rom.authorize(site, end, 'Native Bag number renderers')


def validate(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        return []
    live = tuple(rom.read(site, 2) for site in SITES)
    if live not in ((BEFORE,) * len(SITES), (AFTER,) * len(SITES)):
        return [{'severity': 'error', 'message': 'Bag quantity widths differ'}]
    hook = rom.read(BERRY_HOOK, len(BERRY_BEFORE))
    if hook == BERRY_BEFORE:
        return []
    address, = struct.unpack_from('<I', hook, 6)
    target = (address & ~1) - GBA_BASE
    code = _berry_number_code()
    if (target % 4 == 0 and (target, target + len(code)) in rom.allocations
            and hook == _berry_hook(address)
            and rom.read(target, len(code)) == code):
        return []
    return [{'severity': 'error', 'message': 'Bag berry number renderer differs'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(site, 2) != BEFORE for site in SITES):
        raise RomError('Bag counts require the original quantity instructions')
    with rom.transaction('Display three-digit quantities in the Bag'):
        for site in SITES:
            rom.write(site, AFTER)
    return {'quantity_width': 3, 'sites': SITES, 'bytes': len(AFTER) * len(SITES)}


def install_berry_numbers(project):
    rom = project.rom
    authorize(rom)
    if rom.read(BERRY_HOOK, len(BERRY_BEFORE)) != BERRY_BEFORE:
        raise RomError('Berry numbers require the original Bag formatter')
    code = _berry_number_code()
    with rom.transaction('Display collection numbers for all berries'):
        target = _allocate_best(rom, len(code), 0, len(rom.source))
        rom.write(target, code)
        rom.write(BERRY_HOOK, _berry_hook(GBA_BASE + target))
        assert not validate(project)
    return {'hook': BERRY_HOOK, 'runtime': target, 'extended_items': [704, 727],
            'aliases': dict(zip(range(762, 766), BERRY_ALIASES, strict=True))}
