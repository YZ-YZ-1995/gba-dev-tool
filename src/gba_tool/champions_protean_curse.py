"""Resolve Curse after Protean or Libero changes the user's type."""

import struct

from . import native_glaive_rush
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MOVE, EFFECT, GHOST = 174, 0x68, 7
FIELD = 0x1D046E8
STOCK_SCRIPT = 0x09D04914
GHOST_SCRIPT, GHOST_PP = 0x082D98E5, 0x082D98F8
STAT_CHECKS = 0x09D0491C
BEFORE = struct.pack('<I', STOCK_SCRIPT)
DEPENDENCIES = (
    (0x1D04914, 0x1D04951),  # Native non-Ghost form and its stat checks.
    (0x2D98E5, 0x2D9935),    # Native Ghost form, including PP and HP cost.
    (0x1D77128, 0x1D7712C),  # AttackString dispatch.
    (0x1D771C0, 0x1D771C4),  # The goto command.
    (0x1D77228, 0x1D7722C),  # Type-conditional jump.
    (0x1D772F8, 0x1D772FC),  # Various, including selecting a random foe.
    (0x4F7EC, 0x4F7F0),     # Various subcommand 3.
    (0x4F8CC, 0x4F8E4),     # Current move and target globals.
    (0x458E0, 0x4591C),     # Native GetMoveTarget entry.
    (0x45A28, 0x45AB8),     # Native random eligible foe and redirection.
)


def _ghost_jump(target):
    return struct.pack('<BBBI', 0x42, 1, GHOST, target)


def _goto(target):
    return struct.pack('<BI', 0x28, target)


def program(start):
    # Champions console reproduction: https://www.smogon.com/forums/posts/11074382/
    # Preserve normally chosen Ghost targets. AttackString processes the
    # native type-change Ability before the remaining users choose a form.
    initial = _ghost_jump(GHOST_SCRIPT) + b'\x00\x02'
    normal = _goto(STAT_CHECKS)
    converted = b'\x76\x01\x03' + _goto(GHOST_PP)
    new_target = start + len(initial) + len(_ghost_jump(0)) + len(normal)
    return initial + _ghost_jump(new_target) + normal + converted


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD:FIELD+4] != BEFORE
            or rom.source[STOCK_SCRIPT-GBA_BASE:STAT_CHECKS-GBA_BASE] != _ghost_jump(GHOST_SCRIPT)+b'\x00'
            or rom.source[GHOST_PP-GBA_BASE] != 3):
        raise RomError('Champions Curse requires the verified native move forms')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Champions Curse native dependency differs at {start:#x}')
    canceler = native_glaive_rush.HOOKS[0]
    if native_glaive_rush.normalized_native_bytes(rom, canceler, canceler+4) != rom.source[canceler:canceler+4]:
        raise RomError('Champions Curse requires the native attack canceler or the owned Glaive Rush extension')
    if rom.pointer(0x4591C) != rom.pointer(0x1CC):
        raise RomError('Champions Curse native targeting uses a different move table')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD:FIELD+4] != BEFORE:
        raise RomError('Champions Curse requires the verified effect table')
    if not rom._writable(FIELD, FIELD+4):
        rom.authorize(FIELD, FIELD+4, 'Resolve Curse after the native type change')


def _owner(rom):
    _dependencies(rom)
    start = rom.pointer(FIELD)
    payload = program(GBA_BASE+start)
    if (start % 4 or (start, start+len(payload)) not in rom.allocations
            or rom.read(start, len(payload)) != payload):
        raise RomError('Champions Curse script allocation differs')
    return start


def approved_references(rom):
    try:
        return {} if rom.read(FIELD, 4) == BEFORE else {FIELD: GBA_BASE+_owner(rom)}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(FIELD, 4) != BEFORE:
            _owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if rom.read(FIELD, 4) != BEFORE:
        raise RomError('Champions Curse effect has already changed')
    stats = project.adapter.move_offset('stats')
    row = rom.read(stats+MOVE*12, 12)
    if (row[0], row[2], row[6], row[10]) != (EFFECT, GHOST, 0, 2):
        raise RomError('Champions Curse requires the native variable-target move')
    size = len(program(0))
    with rom.transaction('Resolve Curse after Protean or Libero'):
        start = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(start, program(GBA_BASE+start))
        rom.write_pointer(FIELD, start)
        _owner(rom)
    return {'move': MOVE, 'script': start, 'runtime_bytes': size}
