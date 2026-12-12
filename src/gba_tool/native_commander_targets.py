"""Exclude commanding Tatsugiri from native Perish Song and Teatime scans."""

import struct

from . import native_commander as commander
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


PERISH, TEATIME = 0x53884, 0x1D65AEC
HOOKS = ((PERISH, bytes.fromhex('1168081c28400028'), 0),
         (TEATIME, bytes.fromhex('6343019ad318d88d'), 2))
EVIDENCE = (
    (0x1D773E8, bytes.fromhex('5d380508')),
    (0x1D7A128, bytes.fromhex('c55ad609')),
    (0x1D0640A, bytes.fromhex('0083b6001a9f2d08015e8a2d080000')),
)


def scan(state):
    def hidden(actor):
        return [('h', 0xB40F, actor << 3), *_call(state), ('h', 0x2101, 0x4208, 0xBC0F)]

    perish = _assemble([
        *hidden(3), ('b', 1, 'skip'), ('h', *struct.unpack('<4H', HOOKS[0][1])),
        *_jump(0x0805388D), ('label', 'skip'), *_jump(0x0805389D),
        ('label', 'call'), ('h', 0x4718),
    ])
    teatime = _assemble([
        *hidden(4), ('b', 1, 'skip'), ('h', *struct.unpack('<4H', HOOKS[1][1])),
        *_jump(0x09D65AF5), ('label', 'skip'), *_jump(0x09D65AF9),
        ('label', 'call'), ('h', 0x4718),
    ])
    return perish, teatime


def patch(register, target):
    return struct.pack('<HHI', 0x4800 | register << 8, 0x4700 | register << 3, GBA_BASE + target + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(before)] != before for site, before, _ in HOOKS)
            or any(rom.source[site:site + len(raw)] != raw for site, raw in EVIDENCE)):
        raise RomError('Commander target scans require the verified native battle source')
    for site, before, _ in HOOKS:
        if not rom._writable(site, site + len(before)):
            rom.authorize(site, site + len(before), 'Commander Perish Song and Teatime target scans')


def payload(rom):
    if any(rom.read(site, len(raw)) != raw for site, raw in EVIDENCE):
        raise RomError('Commander target scan script dispatch differs')
    state = GBA_BASE + commander.owner(rom)['state']
    perish, teatime = scan(state)
    return perish + teatime, (0, len(perish))


def owner(rom):
    data, offsets = payload(rom)
    address = rom.pointer(PERISH + 4) - 1
    if (address & 3 or (address, address + len(data)) not in rom.allocations
            or rom.read(address, len(data)) != data):
        raise RomError('Commander target scans complete allocation differs')
    for (site, before, register), offset in zip(HOOKS, offsets):
        if rom.read(site, len(before)) != patch(register, address + offset):
            raise RomError(f'Commander target scan hook differs at {site:#x}')
    return address


def validate(project):
    rom = project.rom
    if all(rom.read(site, len(before)) == before for site, before, _ in HOOKS):
        return []
    try:
        owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Commander targets: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(site, len(before)) != before for site, before, _ in HOOKS):
        raise RomError('Commander target scans are already installed or changed')
    data, offsets = payload(rom)
    with rom.transaction('Exclude hidden Commander from Perish Song and Teatime eligibility'):
        address = _allocate_best(rom, len(data), 0, len(rom.source))
        rom.write(address, data)
        for (site, _, register), offset in zip(HOOKS, offsets):
            rom.write(site, patch(register, address + offset))
        owner(rom)
    return {'runtime': address, 'bytes': len(data), 'extra_ram': 0}
