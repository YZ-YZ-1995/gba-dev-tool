"""Print three- and four-digit Pokédex numbers in the native list and entry views."""

import struct

from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


LIST = 0xBD194
LIST_PRINTER = 0xBD1CC
FORMAT = LIST + 12
DETAIL = 0xC025A
DECIMAL = 0x8CC0
LIST_BEFORE = bytes.fromhex('01ac301c64212af2e5fca130a07001ad301c64212af21afd041c2404240c201c0a21')
DETAIL_BEFORE = bytes.fromhex('0222032348f72ffd')
DEPENDENCIES = ((0xBD154, 0xBD176), (0xBD180, LIST), (LIST_PRINTER, 0xBD1E8),
                (0x55D2B8, 0x55D2BE), (0xC0234, DETAIL), (DETAIL + 8, 0xC027E),
                (0x5E8D4F, 0x5E8D55), (DECIMAL, 0x8D70), (0x2EC7D4, 0x2EC7F4))


def _call(site, destination):
    return _bl(GBA_BASE + site, GBA_BASE + destination)


def parts():
    # The list's existing two-byte prefix and eight-byte stack buffer hold
    # either three or four digits plus the terminator. The old division code
    # is replaced by a helper callable from the list and the entry screen.
    resume = 0xE000 | ((LIST_PRINTER - (LIST + 14)) // 2)
    render_list = (struct.pack('<HHH', 0xA801, 0x3002, 0x1C31)
                   + _call(LIST + 6, FORMAT) + struct.pack('<H', resume))
    # Native decimal formatter ABI: r0=destination, r1=number,
    # r2=leading zeroes, r3=minimum digit count. 250 << 2 is 1000.
    formatter = (struct.pack('<8H', 0xB500, 0x22FA, 0x0092, 0x2303, 0x4291, 0xD300, 0x2304, 0x2202)
                 + _call(FORMAT + 16, DECIMAL) + struct.pack('<H', 0xBD00))
    render_detail = _call(DETAIL, FORMAT) + b'\xC0\x46' * 2
    return ((LIST, LIST_BEFORE, render_list + formatter), (DETAIL, DETAIL_BEFORE, render_detail))


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(
            len(before) != len(after) or rom.source[site:site + len(before)] != before
            for site, before, after in parts()):
        raise RomError('Four-digit Pokédex numbers require the verified native screens')
    for site, before, _ in parts():
        end = site + len(before)
        if not rom._writable(site, end):
            rom.authorize(site, end, 'Native Pokédex number renderers')


def _dependencies(rom):
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Pokédex number renderer dependency differs at {start:#x}')


def validate(project):
    rom = project.rom
    if all(rom.read(site, len(before)) == before for site, before, _ in parts()):
        return []
    try:
        _dependencies(rom)
        if any(rom.read(site, len(after)) != after for site, _, after in parts()):
            raise RomError('Pokédex number renderers differ or are only partially installed')
        return []
    except RomError as error:
        return [{'severity': 'error', 'message': f'Four-digit Pokédex numbers: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if any(rom.read(site, len(before)) != before for site, before, _ in parts()):
        raise RomError('Four-digit Pokédex numbers require untouched native renderers')
    with rom.transaction('Render four-digit Pokédex numbers when needed'):
        for site, _, after in parts():
            rom.write(site, after)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'screens': ['list', 'details', 'capture'], 'allocated_bytes': 0,
            'bytes_written': sum(len(after) for _, _, after in parts())}
