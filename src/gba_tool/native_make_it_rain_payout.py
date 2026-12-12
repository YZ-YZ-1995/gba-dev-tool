"""Credit each successful Make It Rain target to the original Pay Day pot."""

import struct

from . import native_make_it_rain as rain
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


HOOK = 0x1D5A750
BEFORE = bytes.fromhex('912364205b009942')
POT = 0x0202432E
DESCRIPTION = '命中后散落钱币，获胜后可拾取。自身特攻下降两级。'
NATIVE_PAYDAY = bytes.fromhex('05232a352a785343364a1188cb1835498b4203dd01235b42138049e11380')


def program():
    # This branch is reached once per target after the native hit-result gate.
    return _assemble([
        ('ldr', 0, rain.MOVE), ('h', 0x4281), ('b', 1, 'native'),
        ('ldr', 0, 0x0202420B), ('h', 0x7800, 0x2803), ('b', 8, 'native'),
        ('ldr', 2, 0x02024076), ('h', 0x5C12, 0x07D2), ('b', 4, 'native'),
        ('h', 0x2258, 0x4350), ('ldr', 2, 0x020240AE),
        ('h', 0x5C10, 0x2205, 0x4350), ('ldr', 2, POT),
        ('h', 0x8813, 0x18C0), ('ldr', 3, 0xFFFF), ('h', 0x4298),
        ('b', 9, 'credit'), ('h', 0x0018), ('label', 'credit'), ('h', 0x8010),
        ('label', 'native'), ('h', *struct.unpack('<4H', BEFORE)),
        ('ldr', 2, GBA_BASE + HOOK + 9), ('h', 0x4710),
    ])


def patch(start):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + start + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE
            or rom.source[0x1D5656E:0x1D5656E + len(NATIVE_PAYDAY)] != NATIVE_PAYDAY):
        raise RomError('Make It Rain payout requires the verified action and Pay Day paths')
    if not rom._writable(HOOK, HOOK + 8):
        rom.authorize(HOOK, HOOK + 8, 'Make It Rain native coin payout')


def _owner(project):
    rom = project.rom
    start = rom.pointer(HOOK + 4) - 1
    code = program()
    text = encode_text(DESCRIPTION)
    desc = project.move_addition.offset('descriptions') + (rain.MOVE - 1) * 4
    label = rom.pointer(desc)
    if (rom.read(HOOK, 8) != patch(start)
            or (start, start + len(code)) not in rom.allocations
            or rom.read(start, len(code)) != code
            or (label, label + len(text)) not in rom.allocations
            or rom.read(label, len(text)) != text
            or rain.validate(project)):
        raise RomError('Make It Rain payout runtime or base move differs')
    return start, label


def validate(project):
    if project.rom.read(HOOK, 8) == BEFORE:
        return []
    try:
        _owner(project)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom, moves = project.rom, project.move_addition
    authorize(rom)
    if (rom.read(HOOK, 8) != BEFORE or rain.validate(project)
            or rom.read(moves.offset('stats') + rain.MOVE * 12, 12) != rain.ROW
            or rom.read(0x1D5656E, len(NATIVE_PAYDAY)) != NATIVE_PAYDAY):
        raise RomError('Make It Rain payout needs the installed move and original reward handling')
    code, text = program(), encode_text(DESCRIPTION)
    with rom.transaction('Credit Make It Rain to the native battle coin pot'):
        start = _allocate_best(rom, len(code), 0, len(rom.source))
        rom.write(start, code)
        label = _allocate_best(rom, len(text), 0, len(rom.source))
        rom.write(label, text)
        rom.write(HOOK, patch(start))
        rom.write_pointer(moves.offset('descriptions') + (rain.MOVE - 1) * 4, label)
        _owner(project)
    return {'move': rain.MOVE, 'multiplier_per_target': 5, 'runtime': start, 'description': label}
