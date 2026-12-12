"""Use local sunshine for defense against a Mega Sol user's attacks."""

import struct

from . import native_mega_sol as core, native_snowscape, ruin_abilities
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


HOOK = 0x1D5FD2C
BEFORE = _bl(GBA_BASE + HOOK, 0x09D38056)
DEPENDENCIES = (
    (0x1D5FC78, 0x1D5FC92),  # Native attacker slot and defense selector
    (0x1D5FD1C, HOOK),       # Stage division inputs
    (0x1D5FD9C, 0x1D5FDB0),  # Continuation after the defender's ability query
)


def entry(ruin_defense):
    # Replay the division and preserve its registers. The next native site
    # still calls Ruin. The local path runs that same helper at the stock SP.
    return _assemble([
        *_call(0x09D38057), ('h', 0xB50F, 0x9809), *core.has_mega_sol(),
        ('h', 0xBC0F, 0xB001), ('b', 1, 'local'), *_jump(0x09D5FD31),
        ('label', 'local'), *_call(ruin_defense), ('h', 0x2580, 0x016D, 0x2B01),
        ('b', 1, 'no_weather'),
        # Special moves still run the original Flower Gift lookup and fixed
        # point multiplier before processing the defender's other abilities.
        ('h', 0x2300, 0x227A, 0x9300, 0x0021, 0x200D), *_call(0x09D45F5D),
        ('h', 0x2800), ('b', 0, 'no_weather'),
        ('h', 0x3801, 0x0600, 0x0E00, 0x2101), *_call(0x09D45ABD),
        ('h', 0x2800), ('b', 0, 'no_weather'),
        ('h', 0x21C0, 0x0149, 0x0028), *_call(0x09D5E2B3), ('h', 0x0005),
        ('label', 'no_weather'),
        # Replay the native defender ability query that the snow extension
        # normally runs after its weather multiplier. r6 remains unchanged.
        ('h', 0x223F, 0x9904, 0x0020), *_call(0x09D61905),
        *_jump(0x09D5FD9D), *core.call_return(),
    ])


def veneer(address):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + address + 1)


def _dependencies(rom):
    core._owner(rom)
    native_snowscape._owner(rom)
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mega Sol defense native dependency differs at {start:#x}')
    ruin = ruin_abilities
    call_sites = [_bl_target(GBA_BASE + at, rom.read(at, 4)) - GBA_BASE for at in ruin.HOOKS]
    shared = rom.pointer(call_sites[0] + len(ruin.attack(0)) - 4) - 1
    if not ruin.attack_matches(rom, call_sites[0], shared):
        raise RomError('Mega Sol defense requires the complete native Ruin attack owner')
    for address, blob in ((call_sites[1], ruin.defense(GBA_BASE + shared)), (shared, ruin.helper())):
        if (address, address + len(blob)) not in rom.allocations or rom.read(address, len(blob)) != blob:
            raise RomError('Mega Sol defense requires the complete native Ruin owner')
    return GBA_BASE + call_sites[1] + 1


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE:
        raise RomError('Mega Sol defense requires the verified native defense hook')
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'Mega Sol native defense weather rules')


def _owner(rom):
    ruin_defense = _dependencies(rom)
    near = _bl_target(GBA_BASE + HOOK, rom.read(HOOK, 4)) - GBA_BASE
    address = rom.pointer(near + 4) - 1
    blob = entry(ruin_defense)
    if (near % 4 or address % 4 or (near, near + 8) not in rom.allocations
            or rom.read(near, 8) != veneer(address)
            or (address, address + len(blob)) not in rom.allocations or rom.read(address, len(blob)) != blob):
        raise RomError('Mega Sol defense hook or owned code differs')
    return near, address, ruin_defense


def approved_references(rom):
    try:
        near, address, ruin_defense = _owner(rom)
        blob = entry(ruin_defense)
        link, = (offset for offset in range(0, len(blob), 4)
                 if struct.unpack_from('<I', blob, offset)[0] == ruin_defense)
        return {near + 4: GBA_BASE + address + 1, address + link: ruin_defense}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(HOOK, len(BEFORE)) != BEFORE:
            _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Mega Sol defense: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    ruin_defense = _dependencies(rom)
    if rom.read(HOOK, len(BEFORE)) != BEFORE:
        raise RomError('Mega Sol defense requires the original defense calculation')
    blob = entry(ruin_defense)
    with rom.transaction('Apply Mega Sol to the native sand and snow defense modifiers'):
        near = _allocate_best(rom, 8, HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22))
        address = _allocate_best(rom, len(blob), 0, len(rom.data))
        rom.write(address, blob)
        rom.write(near, veneer(address))
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + near))
        _owner(rom)
    return {'ability': core.ABILITY, 'entry': address, 'veneer': near, 'runtime_bytes': len(blob) + 8}
