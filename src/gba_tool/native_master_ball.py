"""Route a thrown Master Ball to the original successful capture script."""

import struct

from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, ITEM_TABLE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


SITE = 0x1D611F4
BEFORE = bytes.fromhex('029a934259d8002c')
OPCODE = 0x1D774DC
ENTRY, FAILURE, SUCCESS = 0x09D610D9, 0x09D612AF, 0x09D61229
LAST_ITEM, RESULTS = 0x02024208, 0x03005D10


def _payload():
    # The wild throw handler has already dispatched protected battles.
    return _assemble([
        ('ldr', 0, LAST_ITEM), ('h', 0x8800, 0x2801), ('b', 1, 'other_ball'),
        ('ldr', 0, RESULTS), ('h', 0x7942, 0x2302, 0x431A, 0x7142, 0x2504),
        ('ldr', 0, SUCCESS), ('h', 0x4700),
        ('label', 'other_ball'), ('h', 0x9A02, 0x4293), ('b', 8, 'over_level'),
        ('h', 0x2C00), ('ldr', 0, (GBA_BASE + SITE + 8) | 1), ('h', 0x4700),
        ('label', 'over_level'), ('ldr', 0, FAILURE), ('h', 0x4700),
    ])


def _hook(code):
    return struct.pack('<HHI', 0x4800, 0x4700, GBA_BASE + code + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + 8] != BEFORE:
        raise RomError('Master Ball requires the verified native capture routine')
    if not rom._writable(SITE, SITE + 8):
        rom.authorize(SITE, SITE + 8, 'Guarantee Master Ball capture')


def _check_dependencies(rom):
    if rom.read(OPCODE, 4) != struct.pack('<I', ENTRY):
        raise RomError('Master Ball throw opcode no longer uses the verified capture routine')
    for start, end in ((ENTRY - GBA_BASE - 1, SITE), (SITE + 8, 0x1D61358)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Master Ball capture routine dependencies differ')
    table, _ = item_layout(rom)
    old_row = ITEM_TABLE + ITEM_STRIDE
    if rom.read(table + ITEM_STRIDE, 16) != rom.source[old_row:old_row + 16]:
        raise RomError('Original Master Ball identity differs')


def owner(rom):
    _check_dependencies(rom)
    code = rom.pointer(SITE + 4) - 1
    payload = _payload()
    if (rom.read(SITE, 8) != _hook(code) or (code, code + len(payload)) not in rom.allocations
            or rom.read(code, len(payload)) != payload):
        raise RomError('Master Ball guarantee runtime differs')
    return code


def validate(project):
    try:
        if project.rom.read(SITE, 8) != BEFORE:
            owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _check_dependencies(rom)
    if rom.read(SITE, 8) != BEFORE:
        raise RomError('Master Ball hook site is already occupied')
    payload = _payload()
    with rom.transaction('Guarantee Master Ball capture in the original wild throw routine'):
        code = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(code, payload)
        rom.write(SITE, _hook(code))
        owner(rom)
    return {'item': 1, 'hook': SITE, 'code': code, 'code_bytes': len(payload)}
