"""Use the native Charge volatile until the next Electric-type move."""
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

TURN, MOVE = 0x411D2, 0x1D5A154
TURN_BEFORE = bytes.fromhex('0139')
TURN_AFTER = bytes.fromhex('c046')
MOVE_BEFORE = bytes.fromhex('002c00d09ae0fbf7f7f9294a')
DEPENDENCIES = (
    (0x411BC, TURN), (TURN + 2, 0x41208),  # Native low-nibble timer and status bit.
    (0x1D586E8, 0x1D58714),               # Move-end script mode/type and case dispatch.
    (MOVE + 12, 0x1D5A168),               # Native bytecode continuation.
    (0x1D5554C, 0x1D55584),               # Native cleanup call.
    (0x1D5A290, 0x1D5A29C),               # The normal return when cleanup is pending.
)


def entry(core):
    return _assemble([
        ('h', 0x2C00), ('b', 1, 'pending'),
        # A scoped move-end command may run before other targets or strikes.
        ('ldr', 0, 0x02024214), ('h', 0x6800, 0x7840, 0x2800), ('b', 1, 'cleanup'),
        *_call(0x09D4B134),
        # Repeating Charge never consumes the existing effect, even upon failure.
        ('ldr', 1, 0x020241EA), ('h', 0x8809), ('ldr', 2, 268), ('h', 0x4291),
        ('b', 1, 'apply'), ('h', 0x2000),
        ('label', 'apply'), *_call(core),
        ('label', 'cleanup'), *_call(0x09D5554C),
        ('ldr', 2, 0x02024214), ('ldr', 3, 0x09D5A161), ('h', 0x4718),
        ('label', 'pending'), ('ldr', 3, 0x09D5A291), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def lifecycle():
    return _assemble([
        ('h', 0xB470),
        ('ldr', 4, 0x020242CE),  # First battler's packed Charge timer (stride 28).
        ('h', 0x280D), ('b', 1, 'advance'),
        ('ldr', 1, 0x0202420B), ('h', 0x7809, 0x221C, 0x434A, 0x18A2, 0x7813),
        ('h', 0x200F, 0x4018, 0x2801), ('b', 1, 'advance'),
        # Spend an existing charge without disturbing the timer's high nibble.
        ('h', 0x3B01, 0x7013, 0x0089), ('ldr', 3, 0x020242AC),
        ('h', 0x18C9, 0x784A, 0x2302, 0x439A, 0x704A),
        ('label', 'advance'), ('ldr', 6, 0x0202406C), ('h', 0x7836, 0x2500),
        # A newly granted charge becomes eligible to spend after this move.
        ('label', 'battler'), ('h', 0x42B5), ('b', 2, 'done'),
        ('h', 0x7820, 0x210F, 0x4001, 0x2902), ('b', 1, 'next'),
        ('h', 0x3801, 0x7020),
        ('label', 'next'), ('h', 0x341C, 0x3501), ('b', 14, 'battler'),
        ('label', 'done'), ('h', 0xBC70, 0x4770),
    ])


def hook(target):
    return struct.pack('<HHIHH', 0x4B00, 0x4718, GBA_BASE + target + 1, 0x46C0, 0x46C0)


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[MOVE:MOVE + 12] != MOVE_BEFORE
            or rom.source[TURN:TURN + 2] != TURN_BEFORE
            or any(rom.read(start, end - start) != rom.source[start:end]
                   for start, end in DEPENDENCIES)):
        raise RomError('Charge lifecycle requires the verified native turn and move-end paths')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Charge lifecycle requires the verified ROM source')
    for at, size in ((TURN, 2), (MOVE, 12)):
        if not rom._writable(at, at + size):
            rom.authorize(at, at + size, 'Shared native Charge lifecycle')


def owner(rom):
    move, turn = rom.read(MOVE, 12), rom.read(TURN, 2)
    if move == MOVE_BEFORE and turn == TURN_BEFORE:
        return None
    at = struct.unpack_from('<I', move, 4)[0] - GBA_BASE - 1
    size = len(entry(GBA_BASE))
    runtime = lifecycle()
    if move != hook(at) or turn != TURN_AFTER or (at, at + size) not in rom.allocations:
        raise RomError('Charge lifecycle requires both hooks and the complete registered runtime')
    raw = rom.read(at, size)
    # The lifecycle call's literal precedes the four native continuation literals.
    core = struct.unpack_from('<I', raw, size - 20)[0] - GBA_BASE - 1
    if (raw != entry(GBA_BASE + core) or (core, core + len(runtime)) not in rom.allocations
            or rom.read(core, len(runtime)) != runtime):
        raise RomError('Charge lifecycle requires both hooks and the complete registered runtime')
    _dependencies(rom)
    return {'entry': at, 'lifecycle': core}


def validate(project):
    try:
        owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Charge lifecycle: ' + str(error)}]


def install(project):
    rom = project.rom
    if owner(rom) is not None:
        raise RomError('Charge lifecycle is already installed')
    _dependencies(rom)
    authorize(rom)
    with rom.transaction('Keep Charge until an Electric-type move'):
        runtime = lifecycle()
        core = _allocate_best(rom, len(runtime), 0, len(rom.data))
        payload = entry(GBA_BASE + core)
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(core, runtime)
        rom.write(at, payload)
        rom.write(TURN, TURN_AFTER)
        rom.write(MOVE, hook(at))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'entry': at, 'lifecycle': core, 'bytes': len(runtime) + len(payload)}
