"""Bring Electro Shot's charge weather into line with the pinned move rules."""

import hashlib
from pathlib import Path
import struct

from . import native_electro_shot as electro, native_mega_sol as core
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTION_REFERENCES
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


SCRIPT_ARGUMENT = 0x1D0514E
SCRIPT_BEFORE, SCRIPT_AFTER = b'\x55\x00', b'\x84\x00'
HOOK = 0x1D7A060  # Various 0x84 originally does nothing.
NATIVE_NO_OP, NATIVE_HERB = 0x09D62745, 0x09D639E9
HOOK_BEFORE = struct.pack('<I', NATIVE_NO_OP)
SCRIPT, CURRENT_MOVE, WEATHER_HIGH = 0x02024214, 0x020241EA, 0x020243CD
SCRIPT_AT_ARGUMENT = GBA_BASE + SCRIPT_ARGUMENT + 2
DEPENDENCIES = (
    (0x1D05136, SCRIPT_ARGUMENT), (SCRIPT_ARGUMENT + 2, 0x1D05168),
    (0x1D7732C, 0x1D77330), (0x1D68670, 0x1D68698),  # Various dispatch and cursor order
    (NATIVE_HERB - GBA_BASE - 1, 0x1D63A34), (NATIVE_NO_OP - GBA_BASE - 1, 0x1D62746),
)
RULES = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
RULES_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'


def entry(electro_entry):
    # Only the exact Meteor Beam family script switched to Various 0x84.
    # Other callers of that formerly empty slot retain the native no-op.
    h, b, literal, label = core.h, core.b, core.literal, core.label
    return _assemble([
        literal(2, SCRIPT), h(0x6810), literal(1, SCRIPT_AT_ARGUMENT), h(0x4288), b(1, 'no_op'),
        literal(0, CURRENT_MOVE), h(0x8800), literal(1, electro.MOVE), h(0x4288), b(1, 'native'),
        h(0xB510), literal(0, core.ATTACKER), h(0x7804, 0x0020, 0x2101),
        *_call(core.HOLD_EFFECT), h(0x28A4), b(0, 'herb'),  # Effective Utility Umbrella
        # The pinned charge rule tries actual ordinary rain first. Heavy rain
        # reaches the user's effective weather, which Mega Sol makes sunny.
        literal(0, WEATHER_HIGH), h(0x7800, 0x2110, 0x4208), b(0, 'legacy'),
        h(0x0020), *core.has_mega_sol(), b(0, 'legacy'),
        label('herb'), h(0xBC10, 0xBC08, 0x469E), *core.tail(NATIVE_HERB),
        label('legacy'), h(0xBC10, 0xBC08, 0x469E),
        label('native'), *core.tail(electro_entry), label('no_op'), *core.tail(NATIVE_NO_OP),
        *core.call_return(),
    ])


def _uninstalled(rom):
    return rom.read(HOOK, 4) == HOOK_BEFORE and rom.read(SCRIPT_ARGUMENT, 2) == SCRIPT_BEFORE


def _electro_owner(rom):
    at = rom.pointer(electro.DISPATCH) - 1
    blob = electro.entry()
    stats = rom.pointer(0x1CC) + electro.MOVE * 12
    desc = rom.pointer(rom.pointer(DESCRIPTION_REFERENCES[0]) + (electro.MOVE - 1) * 4)
    text = encode_text(electro.DESCRIPTION)
    if (at % 4 or (at, at + len(blob)) not in rom.allocations or rom.read(at, len(blob)) != blob
            or rom.read(stats, 12) != electro.ROW
            or rom.read(ANIMATIONS + 4 * electro.MOVE, 4)
            != rom.source[ANIMATIONS + 4 * electro.TEMPLATE:ANIMATIONS + 4 * electro.TEMPLATE + 4]
            or (desc, desc + len(text)) not in rom.allocations or rom.read(desc, len(text)) != text):
        raise RomError('Mega Sol Electro Shot requires the complete original Electro Shot owner')
    return GBA_BASE + at + 1


def _dependencies(rom):
    core._owner(rom)
    if hashlib.sha256(RULES.read_bytes()).hexdigest() != RULES_SHA256:
        raise RomError('Mega Sol Electro Shot pinned move rules differ')
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mega Sol Electro Shot native dependency differs at {start:#x}')
    return _electro_owner(rom)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Mega Sol Electro Shot requires the verified base ROM')
    for at, before in ((HOOK, HOOK_BEFORE), (SCRIPT_ARGUMENT, SCRIPT_BEFORE)):
        if rom.source[at:at + len(before)] != before:
            raise RomError('Mega Sol Electro Shot source dispatch differs')
        if not rom._writable(at, at + len(before)):
            rom.authorize(at, at + len(before), 'Mega Sol native Electro Shot charge rules')


def _owner(rom):
    electro_entry = _dependencies(rom)
    at = rom.pointer(HOOK) - 1
    blob = entry(electro_entry)
    if (at % 4 or (at, at + len(blob)) not in rom.allocations or rom.read(at, len(blob)) != blob
            or rom.read(SCRIPT_ARGUMENT, 2) != SCRIPT_AFTER):
        raise RomError('Mega Sol Electro Shot native routing or owned code differs')
    return at, electro_entry


def approved_references(rom):
    try:
        at, electro_entry = _owner(rom)
        blob = entry(electro_entry)
        link, = (offset for offset in range(0, len(blob), 4)
                 if struct.unpack_from('<I', blob, offset)[0] == electro_entry)
        return {HOOK: GBA_BASE + at + 1, at + link: electro_entry}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if not _uninstalled(project.rom):
            _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Mega Sol Electro Shot: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    electro_entry = _dependencies(rom)
    if not _uninstalled(rom):
        raise RomError('Mega Sol Electro Shot requires the original no-op and script argument')
    blob = entry(electro_entry)
    with rom.transaction('Preserve actual rain priority for Electro Shot with Mega Sol'):
        at = _allocate_best(rom, len(blob), 0, len(rom.data))
        rom.write(at, blob)
        rom.write_pointer(HOOK, at + 1)
        rom.write(SCRIPT_ARGUMENT, SCRIPT_AFTER)
        _owner(rom)
    return {'ability': core.ABILITY, 'move': electro.MOVE, 'entry': at, 'runtime_bytes': len(blob)}
