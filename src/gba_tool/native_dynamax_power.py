"""Use the live move table when a Max Move comes from an appended move ID."""

import struct

from .dragonize import _allocate_best
from .move_addition import NEW_MOVE_ID, RANDOM_MAXIMUM, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump


HOOK = 0x1D5EFB0
BEFORE = bytes.fromhex('eb18572b03d91d4b')
STATS_POINTER = 0x1CC
ORIGINAL_MOVE = 0x02037612
STOCK_POWER = 0x09D85FF0


def code():
    # Power cutoffs are inclusive. Fighting and Poison use the reduced column.
    normal = (90, 100, 110, 120, 130, 140, 150)
    reduced = (70, 75, 80, 85, 90, 95, 100)
    levels = list(zip((44, 54, 64, 74, 109, 149), normal, reduced))
    return _assemble([
        # Replay both stock damaging Max Move ranges, leaving the Z path alone.
        ('ldr', 3, (-780) & 0xFFFFFFFF), ('h', 0x18EB, 0x2B57), ('b', 9, 'max'),
        ('ldr', 3, (-929) & 0xFFFFFFFF), ('h', 0x18EB, 0x2B07), ('b', 9, 'max'),
        *_jump(0x09D5EFC8),
        ('label', 'max'), ('ldr', 2, ORIGINAL_MOVE), ('h', 0x8812),
        ('ldr', 3, NEW_MOVE_ID), ('h', 0x429A), ('b', 3, 'stock'),
        ('ldr', 3, GBA_BASE + RANDOM_MAXIMUM), ('h', 0x681B, 0x429A), ('b', 8, 'done'),
        # Original move ID indexes 12-byte live rows, including later edits.
        ('h', 0x0053, 0x18D2, 0x0092), ('ldr', 3, GBA_BASE + STATS_POINTER),
        ('h', 0x681B, 0x189B, 0x785A, 0x789B, 0x2464, 0x2A00), ('b', 0, 'done'),
        ('h', 0x2B01), ('b', 0, 'reduced'), ('h', 0x2B03), ('b', 0, 'reduced'),
        *(instruction for limit, power, _ in levels
          for instruction in (('h', 0x2400 | power, 0x2A00 | limit), ('b', 9, 'done'))),
        ('h', 0x2400 | normal[-1]), ('b', 14, 'done'),
        ('label', 'reduced'),
        *(instruction for limit, _, power in levels
          for instruction in (('h', 0x2400 | power, 0x2A00 | limit), ('b', 9, 'done'))),
        ('h', 0x2400 | reduced[-1]), ('b', 14, 'done'),
        ('label', 'stock'), ('ldr', 3, STOCK_POWER), ('h', 0x5C9C),
        ('label', 'done'), *_jump(0x09D5EFD2),
    ])


def hook(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE
            or rom.source[STATS_POINTER:STATS_POINTER + 4] != struct.pack('<I', GBA_BASE + STATS)):
        raise RomError('Expanded Dynamax power requires the verified native move layout')
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'Dynamax power for expanded move IDs')


def validate(project):
    rom = project.rom
    try:
        raw = rom.read(HOOK, len(BEFORE))
        if raw == BEFORE:
            return []
        at = rom.pointer(HOOK + 4) - 1
        payload = code()
        if (at & 3 or raw != hook(at) or (at, at + len(payload)) not in rom.allocations
                or rom.read(at, len(payload)) != payload):
            raise RomError('Runtime or hook differs from its registered allocation')
        layout = project.move_addition.layout
        if (rom.pointer(STATS_POINTER) != layout['stats'] or layout['count'] <= NEW_MOVE_ID
                or rom.read(RANDOM_MAXIMUM, 4) != struct.pack('<I', layout['count'] - 1)):
            raise RomError('Live move table or move count differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Dynamax power: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, len(BEFORE)) != BEFORE:
        raise RomError('Dynamax power requires the untouched native hook')
    payload = code()
    with rom.transaction('Use live power for expanded Max Moves'):
        at = _allocate_best(rom, len(payload), 0, len(rom.source))
        rom.write(at, payload)
        rom.write(HOOK, hook(at))
        if issues := validate(project):
            raise RomError(issues[0]['message'])
    return {'hook': HOOK, 'runtime': at, 'size': len(payload)}
