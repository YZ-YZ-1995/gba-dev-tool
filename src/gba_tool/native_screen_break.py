"""Include Raging Bull in the original Aurora Veil removal check."""

import struct

from .dragonize import _allocate_best
from .native_raging_bull import MOVE, ROW
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


SITE, BEFORE = 0x1D60120, bytes.fromhex('03d07d33ff339942')
REMOVE, REDUCE = 0x09D6012B, 0x09D60143
DEPENDENCIES = ((0x1D60106, SITE), (SITE + 8, 0x1D6014E), (0x1D60208, 0x1D6020C))


def _payload():
    # Incoming flags already compare the move with Brick Break. Preserve the
    # stock Psychic Fangs case and its guard against mutating during previews.
    return _assemble([
        ('b', 0, 'remove'), ('ldr', 3, 660), ('h', 0x4299), ('b', 0, 'remove'),
        ('ldr', 3, MOVE), ('h', 0x4299), ('b', 0, 'remove'),
        ('ldr', 3, REDUCE), ('h', 0x4718),
        ('label', 'remove'), ('ldr', 3, REMOVE), ('h', 0x4718),
    ])


def _hook(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + len(BEFORE)] != BEFORE:
        raise RomError('Raging Bull requires the verified Aurora Veil calculation')
    if not rom._writable(SITE, SITE + len(BEFORE)):
        rom.authorize(SITE, SITE + len(BEFORE), 'Apply the native Aurora Veil removal rule to Raging Bull')


def _check_dependencies(rom):
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Native Aurora Veil dependency differs at {start:#x}')
    if rom.read(rom.pointer(0x4E9F0) + 12 * MOVE, 12) != ROW:
        raise RomError('Native Raging Bull move row differs')


def _owner(rom):
    _check_dependencies(rom)
    at, payload = rom.pointer(SITE + 4) - 1, _payload()
    if (at % 4 or rom.read(SITE, len(BEFORE)) != _hook(at)
            or (at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload):
        raise RomError('Raging Bull Aurora Veil runtime differs')
    return at


def validate(project):
    rom = project.rom
    try:
        if rom.read(SITE, len(BEFORE)) != BEFORE:
            _owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _check_dependencies(rom)
    if rom.read(SITE, len(BEFORE)) != BEFORE:
        raise RomError('Raging Bull Aurora Veil check is already occupied')
    payload = _payload()
    with rom.transaction('Break Aurora Veil with Raging Bull'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(SITE, _hook(at))
        _owner(rom)
    return {'move': MOVE, 'hook': SITE, 'runtime': GBA_BASE + at, 'runtime_bytes': len(payload)}
