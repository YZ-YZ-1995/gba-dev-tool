"""Route Tera Blast through the native Attack versus Sp. Atk comparison."""

import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


MOVE, SITE, END = 938, 0x1D6196C, 0x1D619BC
BEFORE = bytes.fromhex('104af8b5031e9342')
DESCRIPTION = '攻击高于特攻时为物理。{换行}其余情况为特殊。'


def code():
    # Preserve the original stack and flags at the two native continuations.
    return _assemble([
        ('h', 0xB5F8), ('ldr', 2, MOVE), ('h', 0x4290), ('b', 0, 'compare_stats'),
        ('ldr', 2, 675), ('h', 0x1E03, 0x4293), ('ldr', 0, GBA_BASE + SITE + 9), ('h', 0x4700),
        ('label', 'compare_stats'), ('ldr', 2, GBA_BASE + SITE + 0x13), ('h', 0x4710),
    ])


def hook(at):
    return struct.pack('<HHI', 0x4A00, 0x4710, GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + 8] != BEFORE:
        raise RomError('Tera Blast requires the verified native move category function')
    if not rom._writable(SITE, SITE + 8):
        rom.authorize(SITE, SITE + 8, 'Tera Blast category selection')


def _check_native(project):
    rom = project.rom
    if rom.read(SITE + 8, END - SITE - 8) != rom.source[SITE + 8:END]:
        raise RomError('Native move category continuations differ')
    row = rom.pointer(0x1CC) + 12 * MOVE
    if rom.read(row + 2, 1) != b'\x00' or rom.read(row + 10, 1) != b'\x01':
        raise RomError('Tera Blast requires the Normal type and the special category bit')
    move = project.adapter.get_record('moves', MOVE)
    if move['name'].strip() != '太晶爆发':
        raise RomError('Unexpected Tera Blast move identity')
    return move


def _owner(project):
    from .native_terastal_moves import DESCRIPTIONS, category_hook

    move = _check_native(project)
    rom = project.rom
    raw = category_hook(rom)
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    description = DESCRIPTIONS[MOVE] if raw != rom.read(SITE, 8) else DESCRIPTION
    payload = code()
    if ((at, at + len(payload)) not in rom.allocations or raw != hook(at)
            or rom.read(at, len(payload)) != payload or move['description'] != description):
        raise RomError('Tera Blast category hook, payload or description differs')


def validate(project):
    try:
        if project.rom.read(SITE, 8) != BEFORE:
            _owner(project)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Tera Blast: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _check_native(project)
    if rom.read(SITE, 8) != BEFORE:
        raise RomError('Tera Blast category hook site is occupied')
    payload = code()
    with rom.transaction('Use Attack or Sp. Atk for Normal-type Tera Blast'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(SITE, hook(at))
        project.adapter.update_record('moves', MOVE, {'description': DESCRIPTION})
        _owner(project)
    return {'move': MOVE, 'type': 0, 'hook': SITE, 'runtime': at, 'runtime_bytes': len(payload)}
