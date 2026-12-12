"""Let damaging moves finish hitting when their extra hazard is already present."""

import hashlib

from .champions_faint_item_effects import SOURCE, SOURCE_SHA256
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, hook


HOOK = 0x1D63C68
BEFORE = bytes.fromhex('2068d4f7fef92060')
NATIVE_FAILURE = 0x09D3806A
DAMAGE_ARGS = 0x09D06561
MOVE_END = 0x082D8A4E
MOVES = (909, 923)  # Stone Axe, Ceaseless Edge.
DEPENDENCIES = (
    (0x1D3806A, 0x1D38076),  # Read the command's script pointer.
    (0x1D63B74, HOOK),
    (HOOK + len(BEFORE), 0x1D63CA8),
    (0x1D06538, 0x1D06572),  # Shared damaging hazard script.
    (0x1D05859, 0x1D05872),  # Standalone hazard script.
)
DAMAGE_CONTINUATION = bytes.fromhex('284e8a2d08')


def _entry():
    # r4 points to the cursor, currently at the native command's branch args.
    # On a damaging hit, skip the failure and the hazard placement message.
    # Standalone hazard moves still jump to their original failure script.
    return _assemble([
        ('h', 0x6820), ('ldr', 3, DAMAGE_ARGS), ('h', 0x4298),
        ('b', 0, 'finished_hit'),
        *_call(NATIVE_FAILURE), ('h', 0x6020, 0xBD10),
        ('label', 'finished_hit'), ('ldr', 0, MOVE_END), ('h', 0x6020, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[HOOK:HOOK+len(BEFORE)] != BEFORE
            or rom.source[0x1D0656D:0x1D06572] != DAMAGE_CONTINUATION
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Damaging hazard moves require the verified scripts and pinned rules')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Damaging hazard move dependency differs at {start:#x}')


def authorize(rom):
    _dependencies(rom)
    if not rom._writable(HOOK, HOOK+len(BEFORE)):
        rom.authorize(HOOK, HOOK+len(BEFORE), 'Keep successful damaging hazard moves on their hit path')


def owner(rom):
    raw = rom.read(HOOK, len(BEFORE))
    if raw == BEFORE:
        return None
    _dependencies(rom)
    at = rom.pointer(HOOK+4)-1
    code = _entry()
    if (at & 3 or raw != hook(at) or (at, at+len(code)) not in rom.allocations
            or rom.read(at, len(code)) != code):
        raise RomError('Damaging hazard move runtime differs from its allocation')
    return at


def approved_references(rom):
    try:
        at = owner(rom)
        return {} if at is None else {HOOK+4: GBA_BASE+at+1}
    except RomError:
        return {}


def validate(project):
    try:
        owner(project.rom)
    except RomError as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if owner(rom) is not None:
        raise RomError('Damaging hazard move hit handling is already installed')
    code = _entry()
    with rom.transaction('Keep Stone Axe and Ceaseless Edge successful when hazards are full'):
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        rom.write(HOOK, hook(at))
        owner(rom)
    return {'moves': list(MOVES), 'hook': HOOK, 'runtime': at, 'runtime_bytes': len(code)}
