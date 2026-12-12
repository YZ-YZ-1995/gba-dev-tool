"""Allow one or two failed actions after ordinary sleep, using the native timer."""

import struct

from .dragonize import _allocate_best
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


RNG = 0x1D4536C
CALLS = (
    (0x1D5A524, bytes.fromhex('0320'), 0x2204, bytes.fromhex('14e0')),
    (0x1D5856C, bytes.fromhex('0320ee70'), 0x255A, bytes.fromhex('04223000')),
)


def _stock(at, replay):
    return _bl(at, RNG) + struct.pack('<HH', replay, 0x1C81)


def _code(at, replay):
    # A stored timer of two or three skips one or two attempted actions.
    return _assemble([
        ('h', 0xB500), *_call(GBA_BASE + RNG),
        ('h', 0x2102, 0x2800), ('b', 0, 'finish'), ('h', 0x3101),
        ('label', 'finish'), ('h', 0xBC08, 0x469E, replay),
        ('ldr', 3, (GBA_BASE + at + 8) | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _hook(target):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Champions sleep requires the verified native battle engine')
    for at, prefix, replay, suffix in CALLS:
        if rom.source[at - len(prefix):at + 8 + len(suffix)] != prefix + _stock(at, replay) + suffix:
            raise RomError('Champions sleep native timer caller differs')
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'Champions ordinary sleep and Effect Spore timer calls')


def _owner(rom):
    targets = []
    for at, prefix, replay, suffix in CALLS:
        if rom.read(at - len(prefix), len(prefix)) != prefix or rom.read(at + 8, len(suffix)) != suffix:
            raise RomError('Champions sleep timer caller operands differ')
        raw = rom.read(at, 8)
        if raw == _stock(at, replay):
            continue
        target = rom.pointer(at + 4) - 1
        payload = _code(at, replay)
        if (target % 4 or raw != _hook(target) or (target, target + len(payload)) not in rom.allocations
                or rom.read(target, len(payload)) != payload):
            raise RomError('Champions sleep timer helper differs from its allocation')
        targets.append(target)
    if targets and len(targets) != len(CALLS):
        raise RomError('Champions sleep requires both timer callers')
    return targets


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if _owner(rom):
        raise RomError('Champions sleep timer is already installed')
    targets = []
    with rom.transaction('Use Champions ordinary sleep duration'):
        for at, _, replay, _ in CALLS:
            payload = _code(at, replay)
            target = _allocate_best(rom, len(payload), 0, len(rom.data))
            rom.write(target, payload)
            rom.write(at, _hook(target))
            targets.append(target)
        if _owner(rom) != targets:
            raise RomError('Champions sleep timer helper readback differs')
    return {'calls': [call[0] for call in CALLS], 'code': targets,
            'stored_turns': [2, 3], 'extra_ram': 0}
