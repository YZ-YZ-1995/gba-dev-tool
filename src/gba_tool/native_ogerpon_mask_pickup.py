"""Use three original hidden-item events near Ogerpon's encounter entrance."""

import struct

from . import native_champions_mega_pickup as events, native_ogerpon_masks as masks
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MAP = (37, 105)
HEADER, ORIGINAL = 0xF31FA0, 0xAEE4C8
POSITIONS = ((21, 40), (21, 39), (21, 38))
FLAGS = (0x26F, 0x279, 0x27D)
REQUIRED_LENGTH = events.EVENTS_SIZE + events.BACKGROUND.size * (1 + len(POSITIONS))
DEPENDENCIES = ((0xAEE34C, 0xAEE4DC), (0xF31FC4, 0xF33368),
                (0xE310C0, 0xE310DC), (0x271CD0, 0x271D52),
                (0x9D6EC, 0x9D7B4), (0x1F00CEC, 0x1F00D88))


def payload(rom, start):
    original = rom.source[ORIGINAL:ORIGINAL + events.EVENTS_SIZE]
    signs = struct.unpack_from('<I', original, 16)[0] - GBA_BASE
    additions = b''.join(
        events.BACKGROUND.pack(*position, 3, 7, 0, item, flag - events.HIDDEN_FLAGS_START)
        for item, position, flag in zip(masks.MASKS, POSITIONS, FLAGS)
    )
    return (original[:3] + bytes((1 + len(FLAGS),)) + original[4:16]
            + struct.pack('<I', GBA_BASE + start + events.EVENTS_SIZE)
            + rom.source[signs:signs + events.BACKGROUND.size] + additions)


def _check(rom, owner=None):
    group = rom.pointer(events.MAP_GROUPS + MAP[0] * 4)
    if (rom.pointer(group + MAP[1] * 4) != HEADER
            or rom.read(HEADER, 4) != rom.source[HEADER:HEADER + 4]
            or rom.read(HEADER + 8, 20) != rom.source[HEADER + 8:HEADER + 28]
            or not masks.recognized(rom, min(masks.MASKS))):
        raise RomError('Mask pickups require the original encounter map and installed masks')
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mask pickup native map or script differs at {start:#x}')
    claims = events._map_flag_claims(rom.data, FLAGS)
    for index, flag in enumerate(FLAGS, 1):
        expected = set() if owner is None else {
            (*MAP, owner + events.EVENTS_SIZE + events.BACKGROUND.size * index)
        }
        if claims[flag] != expected or any(
                struct.pack('<BH', command, flag) in rom.data for command in (0x29, 0x2A, 0x2B)):
            raise RomError(f'Mask pickup flag {flag:#x} has another owner')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HEADER + 4:HEADER + 8] != struct.pack('<I', GBA_BASE + ORIGINAL)
            or rom.source[ORIGINAL:ORIGINAL + 4] != bytes((15, 1, 0, 1))):
        raise RomError('Mask pickup source map or event table differs')
    if not rom._writable(HEADER + 4, HEADER + 8):
        rom.authorize(HEADER + 4, HEADER + 8, 'Native one-time Ogerpon mask pickups')


def _owner(rom):
    at = rom.pointer(HEADER + 4)
    if (at, at + REQUIRED_LENGTH) not in rom.allocations or rom.read(at, REQUIRED_LENGTH) != payload(rom, at):
        raise RomError('Ogerpon mask pickup events differ')
    _check(rom, at)
    return at


def validate(project):
    rom = project.rom
    try:
        if rom.pointer(HEADER + 4) != ORIGINAL:
            _owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.pointer(HEADER + 4) != ORIGINAL:
        raise RomError('Mask pickups require original map event pointer')
    _check(rom)
    with rom.transaction('Add three native one-time Ogerpon mask pickups'):
        at = rom.allocate(REQUIRED_LENGTH, 4)
        rom.write(at, payload(rom, at))
        rom.write_pointer(HEADER + 4, at)
        _owner(rom)
    return {'items': list(masks.MASKS), 'map': MAP, 'positions': POSITIONS, 'flags': FLAGS,
            'runtime_bytes': REQUIRED_LENGTH}
