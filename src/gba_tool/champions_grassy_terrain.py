"""Apply Grassy Terrain recovery in side and port order."""

import struct

from .dragonize import _allocate_best
from .native_stat_abilities import hook
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


SELECTOR, STEP = 0x1D63CBC, 0x1D63D60
SELECTOR_BEFORE = bytes.fromhex('54d9302213006343')
STEP_BEFORE = bytes.fromhex('01342406240ea6e7')
# Restore the logical port index and advance to the original count check.
STEP_AFTER = bytes.fromhex('029c0134c046a6e7')
COUNT, POSITIONS, FLAGS = 0x0202406C, 0x02024076, 0x02022FEC
CONTINUE, ADVANCE, COMPLETE = 0x09D63CC5, 0x09D63D61, 0x09D63D69
DEPENDENCIES = (
    (0x1D0794E, 0x1D0796B),  # Native Grassy Terrain recovery script.
    (0x1D4D69E, 0x1D4D6A8),  # End-of-turn script call.
    (0x1D63CA8, SELECTOR),   # Selector stack frame and native count check.
    (SELECTOR + 8, STEP),    # Original healing rules and damage calculation.
    (STEP + 8, 0x1D63D8C),  # Original script advance and local literals.
    (0x1D68670, 0x1D6869A),  # Native subcommand dispatcher and table address.
    (0x1D79EA4, 0x1D79EA8),  # Subcommand 0x15 entry.
)


def program():
    # Console observation: https://www.smogon.com/forums/threads/champions-battle-mechanics-research.3780372/post-11044010
    # The displaced unsigned branch uses the original battler-count comparison.
    # Save the cursor in the native handler's third stack word, otherwise unused.
    return _assemble([
        ('b', 9, 'complete'), ('h', 0x9402),
        ('ldr', 3, COUNT), ('h', 0x781B, 0x2B04), ('b', 1, 'found'),
        # Swap the two low bits: player left/right, then opponent left/right.
        ('h', 0x0060, 0x2202, 0x4010, 0x0862, 0x4310),
        ('ldr', 3, POSITIONS), ('ldr', 1, FLAGS), ('h', 0x780A, 0x0792),
        ('b', 5, 'start'),
        # Link peers can see opposite sides. Anchor the first side to battler 0.
        ('h', 0x781A, 0x2101, 0x400A, 0x4050),
        ('label', 'start'), ('h', 0x2400),
        ('label', 'lookup'), ('h', 0x5D1A, 0x4282), ('b', 0, 'found'),
        ('h', 0x3401, 0x2C03), ('b', 9, 'lookup'),
        ('ldr', 0, ADVANCE), ('h', 0x4700),
        ('label', 'found'), ('h', 0x2230, 0x0013, 0x4363),
        ('ldr', 0, CONTINUE), ('h', 0x4700),
        ('label', 'complete'), ('ldr', 0, COMPLETE), ('h', 0x4700),
    ])


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[SELECTOR:SELECTOR+8] != SELECTOR_BEFORE
            or rom.source[STEP:STEP+8] != STEP_BEFORE):
        raise RomError('Champions Grassy Terrain requires the reviewed native recovery selector')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Champions Grassy Terrain native dependency differs at {start:#x}')


def authorize(rom):
    _dependencies(rom)
    for at in (SELECTOR, STEP):
        if not rom._writable(at, at+8):
            rom.authorize(at, at+8, 'Champions Grassy Terrain recovery order')


def _stock(rom):
    return rom.read(SELECTOR, 8) == SELECTOR_BEFORE and rom.read(STEP, 8) == STEP_BEFORE


def _owner(rom):
    at = rom.pointer(SELECTOR+4)-1
    data = program()
    if (at % 4 or (at, at+len(data)) not in rom.allocations or rom.read(at, len(data)) != data
            or rom.read(SELECTOR, 8) != hook(at) or rom.read(STEP, 8) != STEP_AFTER):
        raise RomError('Champions Grassy Terrain recovery selector or allocation differs')
    return at


def approved_references(rom):
    try:
        if _stock(rom):
            return {}
        _dependencies(rom)
        return {SELECTOR+4: GBA_BASE+_owner(rom)+1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if _stock(rom):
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
    if not _stock(rom):
        raise RomError('Champions Grassy Terrain recovery selector has already changed')
    data = program()
    with rom.transaction('Apply Grassy Terrain recovery in port order'):
        at = _allocate_best(rom, len(data), 0, len(rom.data))
        rom.write(at, data)
        rom.write(SELECTOR, hook(at))
        rom.write(STEP, STEP_AFTER)
        _owner(rom)
    return {'runtime': at, 'runtime_bytes': len(data), 'doubles_positions': [0, 2, 1, 3]}
