"""Extend the original Mimic, Sketch and Encore gates to the five Torque moves."""

import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


FIRST, LAST = 983, 987
MIMIC, ENCORE, SKETCH = 0x1D53DE4, 0x1D53EF4, 0x52DCC
BEFORE = (bytes.fromhex('0bf02cf9002816d1'), bytes.fromhex('0bf0a4f800280fd1'),
          bytes.fromhex('0918098881469046'))
HOOKS = (MIMIC, ENCORE, SKETCH)
NATIVE_MEMBERSHIP = 0x09D5F041
SKETCH_FAIL = 0x08052F19
SOURCE_WINDOWS = ((0x1D53DD6, 0x1D53DEC), (0x1D53EEE, 0x1D53EFC), (0x52DC4, 0x52DE6))


def membership(site, failure):
    # The original call uses r0 for the move and r1 for each command's list.
    return _assemble([
        ('ldr', 3, FIRST), ('h', 0x1AC3, 0x2B00 | (LAST - FIRST)), ('b', 9, 'banned'),
        *_call(NATIVE_MEMBERSHIP), ('h', 0x2800), ('b', 1, 'banned'),
        *_jump(GBA_BASE + site + 9), ('label', 'banned'), *_jump(failure),
        ('label', 'call'), ('h', 0x4718),
    ])


def sketch():
    # Replay the indexed load and the native high-register arguments first.
    return _assemble([
        ('h', *struct.unpack('<4H', BEFORE[2])), ('ldr', 3, FIRST),
        ('h', 0x1ACB, 0x2B00 | (LAST - FIRST)), ('b', 9, 'banned'),
        ('ldr', 3, GBA_BASE + SKETCH + 9), ('h', 0x4718),
        ('label', 'banned'), ('ldr', 3, SKETCH_FAIL), ('h', 0x4718),
    ])


def programs():
    return membership(MIMIC, 0x09D53E1B), membership(ENCORE, 0x09D53F1D), sketch()


def _patch(start):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + start + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(old)] != old for site, old in zip(HOOKS, BEFORE))):
        raise RomError('Torque copy bans require the verified native command paths')
    for site, old in zip(HOOKS, BEFORE):
        if not rom._writable(site, site + len(old)):
            rom.authorize(site, site + len(old), 'Native Torque copy and repeat checks')


def _original(rom):
    return tuple(rom.read(site, len(old)) for site, old in zip(HOOKS, BEFORE)) == BEFORE


def _owner(rom):
    for site, code in zip(HOOKS, programs()):
        start = rom.pointer(site + 4) - 1
        if (rom.read(site, 8) != _patch(start)
                or (start, start + len(code)) not in rom.allocations or rom.read(start, len(code)) != code):
            raise RomError('Torque copy runtime differs')
    for start, end in SOURCE_WINDOWS:
        raw = bytearray(rom.read(start, end - start))
        for site, before in zip(HOOKS, BEFORE):
            if start <= site and site + len(before) <= end:
                raw[site-start:site-start+len(before)] = before
        if raw != rom.source[start:end]:
            raise RomError('Torque copy native continuation differs')


def validate(project):
    if _original(project.rom):
        return []
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    names = ('灼热暴冲', '黑暗暴冲', '剧毒暴冲', '格斗暴冲', '魔法暴冲')
    if (not _original(rom) or tuple(project.adapter.get_record('moves', move)['name'].strip()
                                   for move in range(FIRST, LAST + 1)) != names):
        raise RomError('Torque copy bans require all five existing moves and untouched hooks')
    code = programs()
    with rom.transaction('Use native failure paths for the five Torque moves'):
        for site, payload in zip(HOOKS, code):
            start = _allocate_best(rom, len(payload), 0, len(rom.data))
            rom.write(start, payload)
            rom.write(site, _patch(start))
        _owner(rom)
    return {'moves': list(range(FIRST, LAST + 1)), 'actions': ['Mimic', 'Encore', 'Sketch'],
            'runtime_bytes': sum(map(len, code))}
