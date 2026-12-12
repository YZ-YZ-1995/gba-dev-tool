"""Let Berserk trigger after damage from Sheer Force-boosted moves."""

import struct

from .dragonize import _allocate_best
from .native_stat_abilities import hook
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


BERSERK = 201
HOOK = 0x1D47228
BEFORE = bytes.fromhex('f53213781b0701d5')
CANCEL, CONTINUE = 0x09D47231, 0x09D47235
DEPENDENCIES = (
    (0x1D471EC, HOOK),       # Damage, stage limit and half-HP crossing.
    (HOOK + 8, 0x1D47240),   # Original exit and remaining-hit guard.
    (0x1D06DE8, 0x1D06E04),  # Native Berserk effect script.
    (0x1D4854C, 0x1D4855A),  # Untriggered ability return.
)


def program():
    # Console test at 17:32: https://www.smogon.com/forums/posts/10949166/
    # r4 holds the effective ability. Anger Shell enters this shared check
    # and keeps the original suppression rule.
    return _assemble([
        ('h', 0x32F5, 0x2C00 | BERSERK), ('b', 0, 'continue'),
        ('h', 0x7813, 0x071B), ('b', 5, 'continue'),
        ('ldr', 3, CANCEL), ('h', 0x4718),
        ('label', 'continue'), ('ldr', 3, CONTINUE), ('h', 0x4718),
    ])


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+len(BEFORE)] != BEFORE:
        raise RomError('Champions Berserk requires the reviewed native ability gate')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Champions Berserk native dependency differs at {start:#x}')


def authorize(rom):
    _dependencies(rom)
    if not rom._writable(HOOK, HOOK+len(BEFORE)):
        rom.authorize(HOOK, HOOK+len(BEFORE), 'Champions Berserk with Sheer Force')


def _owner(rom):
    at = rom.pointer(HOOK+4)-1
    payload = program()
    if (at % 4 or rom.read(HOOK, len(BEFORE)) != hook(at)
            or (at, at+len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload):
        raise RomError('Champions Berserk ability gate or allocation differs')
    return at


def approved_references(rom):
    try:
        if rom.read(HOOK, len(BEFORE)) == BEFORE:
            return {}
        _dependencies(rom)
        return {HOOK+4: GBA_BASE+_owner(rom)+1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if rom.read(HOOK, len(BEFORE)) == BEFORE:
        return []
    try:
        _dependencies(rom)
        _owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, len(BEFORE)) != BEFORE:
        raise RomError('Champions Berserk ability gate has already changed')
    payload = program()
    with rom.transaction('Allow Berserk after Sheer Force damage'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(HOOK, hook(at))
        _owner(rom)
    return {'ability': BERSERK, 'runtime': at, 'runtime_bytes': len(payload)}
