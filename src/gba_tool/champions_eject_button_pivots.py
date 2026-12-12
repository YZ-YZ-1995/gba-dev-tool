"""Keep a hit pivot after an opponent's Eject Button switches them out."""

import hashlib
from pathlib import Path
import struct

from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MOVES = (369, 521, 889)  # U-turn, Volt Switch, Flip Turn.
BUTTON, HOLD_EFFECT = 565, 124
FIELD = 0x1D69F68
LAST_ITEM, CURRENT_MOVE = 0x02024208, 0x020241EA
STOCK_SCRIPT, STOCK_TAIL, SWITCH_TAIL = 0x09D0765E, 0x09D07649, 0x09D0764D
BEFORE = struct.pack('<I', STOCK_SCRIPT)
PREFIX = bytes.fromhex('4f8f5d76d00983c200005d76d009835b000f5d76d009394000'
                       '410d76d009500f5d76d009e20f3a510f02')
SOURCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
SOURCE_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'
DEPENDENCIES = (
    (0x1D045D4, 0x1D045D8),  # Native effect 0x23 script pointer.
    (0x1D05AB5, 0x1D05B3A),  # Original damaging pivot, checks and chooser.
    (0x1D07628, 0x1D076DF),  # Original Red Card, Eject and ability scripts.
    (0x1D69E98, 0x1D69EB8),  # The native Eject Button producers.
)


def program():
    # September 2026 battle footage: https://x.com/DaWoblefet/status/2097592885654761967
    # Start from the Button's native entry. Emergency Exit also jumps into
    # the original shared tail and can leave LastUsedItem alone, so the
    # original tail itself stays intact.
    item_check = struct.pack('<BBIHI', 0x2A, 1, LAST_ITEM, BUTTON, STOCK_TAIL)
    move_checks = b''.join(struct.pack('<BBIHI', 0x2A, 0, CURRENT_MOVE, move, SWITCH_TAIL)
                           for move in MOVES)
    return PREFIX + item_check + move_checks + struct.pack('<BI', 0x28, STOCK_TAIL)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD:FIELD+4] != BEFORE
            or rom.source[STOCK_SCRIPT-GBA_BASE:STOCK_SCRIPT-GBA_BASE+len(PREFIX)] != PREFIX
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Champions Eject Button requires the verified native pivot scripts')
    if not rom._writable(FIELD, FIELD+4):
        rom.authorize(FIELD, FIELD+4, 'Champions Eject Button hit pivots')


def _check_dependencies(project):
    rom = project.rom
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Eject Button native switch dependency differs at {start:#x}')
    items, _ = item_layout(rom)
    if rom.read(items+ITEM_STRIDE*BUTTON+18, 1) != bytes((HOLD_EFFECT,)):
        raise RomError('Eject Button requires its native item effect')
    stats = project.adapter.move_offset('stats')
    for move, move_type in zip(MOVES, (6,13,11)):
        row = rom.read(stats+move*12, 12)
        if (row[0], row[2], row[6]) != (0x23, move_type, 0):
            raise RomError(f'Eject Button requires native single-target pivot {move}')


def _owner(rom):
    start = rom.pointer(FIELD)
    payload = program()
    if (start % 4 or (start, start+len(payload)) not in rom.allocations
            or rom.read(start, len(payload)) != payload):
        raise RomError('Champions Eject Button pivot script differs')
    return start


def approved_references(rom):
    try:
        return {} if rom.read(FIELD, 4) == BEFORE else {FIELD: GBA_BASE+_owner(rom)}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(FIELD, 4) != BEFORE:
            _check_dependencies(project)
            _owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(FIELD, 4) != BEFORE:
        raise RomError('Eject Button native script producer has already changed')
    _check_dependencies(project)
    payload = program()
    with rom.transaction('Keep hit pivots after Eject Button switches the target'):
        start = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(start, payload)
        rom.write_pointer(FIELD, start)
        _owner(rom)
    return {'item': BUTTON, 'moves': list(MOVES), 'script': start, 'runtime_bytes': len(payload)}
