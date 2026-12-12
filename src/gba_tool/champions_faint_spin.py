"""Keep native Rapid Spin cleanup after contact recoil KOs the user."""

import hashlib
from pathlib import Path
import struct

from .champions_faint_item_effects import NOP, SOURCE, SOURCE_SHA256
from .dragonize import _allocate_best
from .native_status_cure_on_hit import HIT_RESULT, NO_EFFECT
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, hook


SITE = 0x1D563D4
BEFORE = bytes.fromhex('23e2')
START = 0x1D563C0
NATIVE = bytes.fromhex('5822934b1b785a431300039ad3181b8d002b00d123e28f481fe2')
MOVES_SOURCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
MOVES_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'
HIT_GATE = 0x1D563D0
GATE_BEFORE = bytes.fromhex('002b00d123e28f48')
GATE_TIMING = bytes.fromhex('002b00d1c0468f48')
RAPID_SPIN, CURRENT_MOVE = 229, 0x020241EA
CLEANUP_SCRIPT, CALL_SCRIPT, SKIP_EFFECT = 0x082DAFC3, 0x09D5681B, 0x09D5681F


def hit_gate():
    # Rapid Spin reaches the move-end selector even with MISS set by Protect.
    # Mortal Spin has its own accuracy gate and may have hit another target.
    return _assemble([
        ('ldr', 0, CURRENT_MOVE), ('h', 0x8800, 0x2800 | RAPID_SPIN), ('b', 1, 'cleanup'),
        ('ldr', 0, HIT_RESULT), ('h', 0x7800, 0x2300 | NO_EFFECT, 0x4218),
        ('b', 1, 'skip'),
        ('label', 'cleanup'), ('ldr', 0, CLEANUP_SCRIPT), ('ldr', 3, CALL_SCRIPT), ('h', 0x4718),
        ('label', 'skip'), ('ldr', 3, SKIP_EFFECT), ('h', 0x4718),
    ])


def _check_dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256
            or hashlib.sha256(MOVES_SOURCE.read_bytes()).hexdigest() != MOVES_SHA256):
        raise RomError('Champions spin timing requires the verified ROM and pinned rule')
    end = START + len(NATIVE)
    current = (rom.read(START, HIT_GATE-START) + GATE_BEFORE
               + rom.read(HIT_GATE+8, end-HIT_GATE-8))
    if rom.source[START:end] != NATIVE or current != NATIVE:
        raise RomError('Champions spin cleanup dependency differs')


def authorize(rom):
    _check_dependencies(rom)
    for start, end in ((HIT_GATE, SITE), (SITE, SITE+2), (SITE+2, HIT_GATE+8)):
        if not rom._writable(start, end):
            rom.authorize(start, end, 'Champions spin cleanup timing')


def hit_owner(rom):
    raw = rom.read(HIT_GATE, 8)
    if raw in (GATE_BEFORE, GATE_TIMING):
        return None
    _check_dependencies(rom)
    at = rom.pointer(HIT_GATE+4)-1
    payload = hit_gate()
    if (at % 4 or raw != hook(at) or (at, at+len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload):
        raise RomError('Rapid Spin successful-hit gate differs')
    return at


def active(rom):
    raw = rom.read(HIT_GATE, 8)
    if raw == GATE_BEFORE:
        return False
    if raw == GATE_TIMING:
        _check_dependencies(rom)
    else:
        hit_owner(rom)
    return True


def approved_references(rom):
    try:
        owner = hit_owner(rom)
        return {} if owner is None else {HIT_GATE+4: GBA_BASE+owner+1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        active(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if active(rom):
        raise RomError('Champions spin cleanup timing is already installed')
    with rom.transaction('Retain Rapid Spin cleanup after the user faints'):
        rom.write(SITE, NOP)
        active(rom)
    return {'moves': [229, 953], 'hook_bytes': 2, 'runtime_bytes': 0}


def extend_hit_gate(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HIT_GATE, 8) != GATE_TIMING:
        raise RomError('Rapid Spin successful-hit gate requires the installed timing rule')
    payload = hit_gate()
    with rom.transaction('Require a successful Rapid Spin hit before clearing hazards'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(HIT_GATE, hook(at))
        hit_owner(rom)
    return {'move': RAPID_SPIN, 'hook': HIT_GATE, 'runtime': at, 'runtime_bytes': len(payload)}
