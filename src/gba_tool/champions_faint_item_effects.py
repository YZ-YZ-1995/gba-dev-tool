"""Keep the native Knock Off and stealing effects after contact recoil KOs the user."""

import hashlib
from pathlib import Path

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


SOURCE = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/battle_move_resolution.c'
SOURCE_SHA256 = 'cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de'
NOP = bytes.fromhex('c046')
# Both two-byte exits follow a read of the attacker's HP and enter the same
# native script exit. Only these effects use the Champions faint timing here.
# The existing item legality, held-item and battle-type checks still run.
SITES = (
    (0x1D561C6, bytes.fromhex('2ae3')),  # Thief and Covet share this effect.
    (0x1D56446, bytes.fromhex('eae1')),  # Knock Off.
)
DEPENDENCIES = (
    (0x1D561B2, bytes.fromhex('3d4a13780293582302994b43fb181b8d002b00d12ae3454bd9784907')),
    (0x1D56434, bytes.fromhex('764a107833004343fb181b8d1600002b00d1eae1774b1b781b071dd5')),
)


def _check_dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Champions faint item effects require the verified ROM and pinned rule')
    for start, native in DEPENDENCIES:
        current = bytearray(rom.read(start, len(native)))
        for site, before in SITES:
            if start <= site < start + len(native):
                offset = site - start
                current[offset:offset+len(before)] = before
        if rom.source[start:start+len(native)] != native or current != native:
            raise RomError(f'Champions faint item-effect dependency differs at {start:#x}')


def authorize(rom):
    _check_dependencies(rom)
    for site, before in SITES:
        if not rom._writable(site, site+len(before)):
            rom.authorize(site, site+len(before), 'Champions faint item effects')


def active(rom):
    words = tuple(rom.read(site, len(before)) for site, before in SITES)
    if words == tuple(before for _, before in SITES):
        return False
    if words != (NOP,) * len(SITES):
        raise RomError('Champions faint item-effect branches differ')
    _check_dependencies(rom)
    return True


def validate(project):
    try:
        active(project.rom)
    except (RomError, ValueError) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if active(rom):
        raise RomError('Champions faint item effects are already installed')
    with rom.transaction('Retain Knock Off and stealing after the user faints'):
        for site, _ in SITES:
            rom.write(site, NOP)
        active(rom)
    return {'moves': [168, 282, 343], 'hook_bytes': 4, 'runtime_bytes': 0}
