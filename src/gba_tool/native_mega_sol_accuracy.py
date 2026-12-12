"""Use the attacker's local sunshine for native move accuracy rules."""

import struct

from . import native_mega_sol as core
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


RAIN, SNOW, SUN = 0x1D4891C, 0x1D48936, 0x1D48AC4
HOOKS = {
    RAIN: bytes.fromhex('fdf71af9'),
    SNOW: bytes.fromhex('fdf70df9'),
    SUN: bytes.fromhex('fdf746f80028f6d0'),
}
DEPENDENCIES = (
    (0x1D4881C, 0x1D48834),  # Native attacker pointer in r6
    (0x1D48904, RAIN), (RAIN + 4, SNOW), (SNOW + 4, 0x1D4895A),
    (0x1D489C4, 0x1D489DE),  # Native numeric accuracy frame and attacker slot
    (0x1D48AB0, SUN), (SUN + 8, 0x1D48AE2),
)


def guarantee_code():
    # Both native weather guarantees check this same predicate. The native
    # ordinary accuracy pass still handles other guaranteed-hit effects.
    return _assemble([
        ('h', 0xB500, 0x7830), *core.has_mega_sol(), ('b', 0, 'field'),
        ('h', 0x2000, 0xBD00), ('label', 'field'), *_call(core.WEATHER_EFFECT),
        ('h', 0xBD00), *core.call_return(),
    ])


def sunny_code():
    # The original Thunder/Hurricane case stores its attacker argument at
    # SP+0x0C. Continue at the native 50% assignment before stage modifiers.
    return _assemble([
        ('h', 0x9803), *core.has_mega_sol(), ('b', 1, 'sunny'),
        *_call(core.WEATHER_EFFECT), ('h', 0x2800), ('b', 0, 'ordinary'),
        *core.tail(0x09D48ACD), ('label', 'sunny'), *core.tail(0x09D48ADF),
        ('label', 'ordinary'), *core.tail(0x09D48ABB), *core.call_return(),
    ])


def _native_hooks(guarantee, sunny):
    return {RAIN: _bl(GBA_BASE + RAIN, GBA_BASE + guarantee),
            SNOW: _bl(GBA_BASE + SNOW, GBA_BASE + guarantee),
            SUN: bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + sunny + 1)}


def _uninstalled(rom):
    return all(rom.read(site, len(before)) == before for site, before in HOOKS.items())


def _dependencies(rom):
    core._owner(rom)
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mega Sol accuracy native dependency differs at {start:#x}')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Mega Sol accuracy requires the verified base ROM')
    for site, before in HOOKS.items():
        if rom.source[site:site + len(before)] != before:
            raise RomError('Mega Sol accuracy source hook differs')
        if not rom._writable(site, site + len(before)):
            rom.authorize(site, site + len(before), 'Mega Sol native weather accuracy rules')


def _owner(rom):
    _dependencies(rom)
    guarantee = _bl_target(GBA_BASE + RAIN, rom.read(RAIN, 4)) - GBA_BASE
    sunny = rom.pointer(SUN + 4) - 1
    if any(rom.read(site, len(blob)) != blob for site, blob in _native_hooks(guarantee, sunny).items()):
        raise RomError('Mega Sol accuracy hook or shared branch differs')
    for start, blob in ((guarantee, guarantee_code()), (sunny, sunny_code())):
        if start % 4 or (start, start + len(blob)) not in rom.allocations or rom.read(start, len(blob)) != blob:
            raise RomError('Mega Sol accuracy owned runtime differs')
    return guarantee, sunny


def approved_references(rom):
    try:
        _, sunny = _owner(rom)
        return {SUN + 4: GBA_BASE + sunny + 1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if not _uninstalled(project.rom):
            _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Mega Sol accuracy: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if not _uninstalled(rom):
        raise RomError('Mega Sol accuracy requires the original weather accuracy branches')
    guarantee, sunny = guarantee_code(), sunny_code()
    with rom.transaction('Apply Mega Sol to the native move accuracy weather rules'):
        near = _allocate_best(rom, len(guarantee), SNOW + 4 - (1 << 22), RAIN + 4 + (1 << 22))
        target = _allocate_best(rom, len(sunny), 0, len(rom.data))
        rom.write(near, guarantee)
        rom.write(target, sunny)
        for site, blob in _native_hooks(near, target).items():
            rom.write(site, blob)
        _owner(rom)
    return {'ability': core.ABILITY, 'guarantee': near, 'sunny': target,
            'runtime_bytes': len(guarantee) + len(sunny)}
