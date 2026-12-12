"""Keep Transform's copied battle statistics when its original party member levels."""

import hashlib
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


HOOK = 0x1D5AF78
BEFORE = bytes.fromhex('3a212000ddf792f8')
MAGIC = b'TFRMLVL1'
DEPENDENCIES = (
    (0x1D5AF40, 0x1D5AF98, '4a3c54a96c485f98761b4853321806c629ff177022f32ff62ec52dae8fd70e15'),
    (0x1D5B014, 0x1D5B054, '1ff8c19fd970d49360e774560aa6e1ae776d3715656096beef5d2d77e6062951'),
    (0x1D380A4, 0x1D380C2, '4d4771833629d01ffb6e17d4f3899cb78f19fc93efdf4e25c21f896eb1f3ed11'),
)


def program():
    # Native r6 is this active BattleMon, with level and current HP already
    # refreshed. Modern Transform preserves its previous maxHP and five copied
    # statistics. Normal actors resume the original maxHP and stat-copy loop.
    return _assemble([
        ('h', 0x6D33, 0x2120, 0x0409, 0x420B), ('b', 1, 'transformed'),
        ('h', 0x213A, 0x0020), *_call(0x09D380A4), *_jump(0x09D5AF81),
        ('label', 'transformed'), *_jump(0x09D5AFA1),
        ('label', 'call'), ('h', 0x4718),
    ])


PAYLOAD = MAGIC + program()
SIZE = len(PAYLOAD)


def hook(address):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + address + len(MAGIC) + 1)


def _dependencies(rom, installed=False):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Transform level refresh requires the verified original ROM')
    for start, end, digest in DEPENDENCIES:
        original = rom.source[start:end]
        if hashlib.sha256(original).hexdigest() != digest:
            raise RomError(f'Transform level refresh source differs at {start:#x}')
        current = bytearray(rom.read(start, end - start))
        if installed and start <= HOOK < end:
            current[HOOK - start:HOOK - start + len(BEFORE)] = BEFORE
        if current != original:
            raise RomError(f'Transform level refresh native dependency differs at {start:#x}')


def authorize(rom):
    if rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE or rom.sha256 != VERIFIED_SHA256:
        raise RomError('Transform level refresh hook source differs')
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'Preserve native Transform statistics during level up')


def _owner(rom):
    raw = rom.read(HOOK, len(BEFORE))
    if raw == BEFORE:
        _dependencies(rom)
        return None
    if raw[:4] != bytes.fromhex('004b1847'):
        raise RomError('Transform level refresh hook is foreign')
    pointer = struct.unpack_from('<I', raw, 4)[0]
    address = pointer - GBA_BASE - len(MAGIC) - 1
    if ((address, address + SIZE) not in rom.allocations or address & 3
            or raw != hook(address) or rom.read(address, SIZE) != PAYLOAD):
        raise RomError('Transform level refresh requires its complete owned payload')
    _dependencies(rom, installed=True)
    return address


def approved_references(rom):
    address = _owner(rom)
    return {} if address is None else {HOOK + 4: GBA_BASE + address + len(MAGIC) + 1}


def install(project):
    rom = project.rom
    authorize(rom)
    if _owner(rom) is not None:
        raise RomError('Transform level refresh is already installed')
    with rom.transaction('Preserve Transform battle statistics during native level up'):
        address = _allocate_best(rom, SIZE, 0, len(rom.data))
        rom.write(address, PAYLOAD)
        rom.write(HOOK, hook(address))
        if _owner(rom) != address:
            raise RomError('Transform level refresh installation did not verify')
    return {'address': address, 'bytes': SIZE, 'hook': HOOK}


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Transform level refresh: {error}'}]
