"""Allow all allocated rows in the original Pokédex list renderer."""

import struct

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


SITES = (0x1257C96, 0x1257D3C, 0x1257D96)
BEFORE = tuple(bytes.fromhex(code) for code in ('f0239b009e421bd8', 'f0239b009c42ead8', 'f0239b009e429bd8'))
# Compare against 1032 and branch on >=, matching the allocated list and its getter.
AFTER = tuple(bytes.fromhex('8123db00') + code[4:7] + b'\xd2' for code in BEFORE)
LIST_CAPACITY = 0x125791C


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + len(code)] != code
                                            for site, code in zip(SITES, BEFORE, strict=True)):
        raise RomError('Pokédex list rendering requires the verified native row guards')
    for site, code in zip(SITES, BEFORE, strict=True):
        if not rom._writable(site, site + len(code)):
            rom.authorize(site, site + len(code), 'Native Pokédex display row limits')


def _guards(rom):
    return tuple(rom.read(site, len(code)) for site, code in zip(SITES, BEFORE, strict=True))


def validate(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or _guards(rom) == BEFORE:
        return []
    if _guards(rom) != AFTER or rom.read(LIST_CAPACITY, 4) != struct.pack('<I', 1032):
        return [{'severity': 'error', 'message': 'Expanded Pokédex display guards or list capacity differ'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if _guards(rom) != BEFORE or rom.read(LIST_CAPACITY, 4) != struct.pack('<I', 1032):
        raise RomError('Pokédex display repair requires stock row guards and the expanded list')
    with rom.transaction('Render expanded National Pokédex list rows'):
        for site, code in zip(SITES, AFTER, strict=True):
            rom.write(site, code)
    return {'guards': SITES, 'row_capacity': 1032, 'bytes_written': sum(map(len, AFTER))}
