"""Keep the native type-changing events from overriding active Terastallization."""

import struct

from . import native_terastal
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


ATTACKER, TARGET, SCRIPT, CURRENT_MOVE = 0x0202420B, 0x0202420C, 0x02024214, 0x020241EA
TYPE_TEST, ONLY_TYPE = 0x09D4B195, 0x09D4B1D5
PROTEAN, COLOR_CHANGE, ADDED_TYPE, ROOST = 0x1D54F14, 0x1D477F8, 0x1D660AE, 0x1D64788
SOAK, REFLECT, CONVERSION, CAMOUFLAGE = 0x1D79F88, 0x1D79F58, 0x1D79FEC, 0x1D774CC
TAR_SHOT, REMOVE_TYPE, TRANSFORM_GATE, TRANSFORM = 0x1D638B0, 0x1D564C8, 0x52074, 0x52168
BEFORE = {site: bytes.fromhex(data) for site, data in (
    (PROTEAN, 'f6f75ef9'), (COLOR_CHANGE, '03f0ccfc'), (ADDED_TYPE, 'e5f771f8'),
    (ROOST, 'e6f704fd'), (SOAK, 'd15ed609'), (REFLECT, 'a928d609'),
    (CONVERSION, '3d46d609'), (CAMOUFLAGE, 'bd600508'),
    (TAR_SHOT, '1b4b19681b4b1a78'), (REMOVE_TYPE, '0c21534a12884a43'),
    (TRANSFORM_GATE, '1348844601785826'),
    (TRANSFORM, '00241e1c12488046'),
)}
RELATIVE = {PROTEAN, COLOR_CHANGE, ADDED_TYPE, ROOST}
ABSOLUTE = {TAR_SHOT, REMOVE_TYPE, TRANSFORM_GATE, TRANSFORM}


def _type_test(active, native, blocked, *, color_change=False):
    stellar = [('h', 0x2900 | native_terastal.STELLAR), ('b', 0, 'blocked')] if color_change else []
    return _assemble([
        ('h', 0xB503), *stellar, *_call(active), ('h', 0x2800), ('b', 1, 'blocked'),
        ('h', 0xBC03, 0xBC08, 0x469E), ('ldr', 3, native), ('h', 0x4718),
        ('label', 'blocked'), ('h', 0xB002, 0x2000 | blocked, 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def _command(active, subject, native, failure):
    # Each locked command follows its existing move-failure script and PP path.
    action = [('ldr', 3, 0x09D65C65), ('h', 0x4718)]
    if failure == 'reflect':
        action = [('ldr', 0, SCRIPT), ('ldr', 1, 0x082D9F1A), ('h', 0x6001, 0x4770)]
    elif failure == 'camouflage':
        action = [('h', 0xB510), ('ldr', 4, SCRIPT), ('h', 0x6820, 0x3001),
                  *_call(0x09D3806B), ('h', 0x6020, 0xBD10)]
    return _assemble([
        ('h', 0xB500), ('ldr', 0, subject), ('h', 0x7800), *_call(active),
        ('h', 0x2800), ('b', 1, 'blocked'), ('h', 0xBC08, 0x469E),
        ('ldr', 3, native), ('h', 0x4718),
        ('label', 'blocked'), ('h', 0xBC08, 0x469E), *action,
        ('label', 'call'), ('h', 0x4718),
    ])


def _remove_type(active):
    # Burn Up and Double Shock still hit. Only skip the loss of type and its text.
    return _assemble([
        ('h', 0xB407, 0x0020), *_call(active), ('h', 0x2800), ('b', 1, 'blocked'),
        ('h', 0xBC07, 0x210C), ('ldr', 2, CURRENT_MOVE), ('h', 0x8812, 0x434A),
        *_jump(0x09D564D1), ('label', 'blocked'), ('h', 0xBC07), *_jump(0x09D5681F),
        ('label', 'call'), ('h', 0x4718),
    ])


def _tar_shot(active, at):
    def program(script):
        return _assemble([
            ('h', 0xB401), ('ldr', 0, TARGET), ('h', 0x7800), *_call(active),
            ('h', 0x2800), ('b', 1, 'speed_only'), ('h', 0xBC01),
            ('ldr', 3, 0x02024218), ('h', 0x6819), ('ldr', 3, ATTACKER), ('h', 0x781A),
            *_jump(0x09D638B9), ('label', 'speed_only'), ('h', 0xBC01),
            ('ldr', 0, script), ('h', 0x6020), *_jump(0x09D63919),
            ('label', 'call'), ('h', 0x4718),
        ])

    # Invoke the same Speed-drop subscript while bypassing the new weakness text.
    return program(at + len(program(0))) + struct.pack('<BIBI', 0x41, 0x09D05FF6, 0x28, 0x082D8A4E)


def _transform_gate(active):
    # Stellar users fail Transform along the original command's failure path.
    return _assemble([
        ('h', 0xB404), ('ldr', 0, ATTACKER), ('h', 0x7800), *_call(active),
        ('h', 0x2800 | (native_terastal.STELLAR + 1), 0xBC04), ('b', 0, 'blocked'),
        ('ldr', 0, TARGET), ('h', 0x4684, 0x7801, 0x2658), *_jump(0x0805207D),
        ('label', 'blocked'), *_jump(0x080520A3), ('label', 'call'), ('h', 0x4718),
    ])


def _transform(active, original_types):
    # Copy the native 36 bytes. A Terastallized user keeps its types. A
    # non-Terastallized copy of a Terastallized target uses the original pair.
    return _assemble([
        ('h', 0xB404), ('ldr', 6, ATTACKER), ('h', 0x7830), *_call(active),
        ('h', 0x2800), ('b', 1, 'own_types'), ('h', 0x7870), *_call(active),
        ('h', 0x2800), ('b', 0, 'target_types'), ('h', 0x7870), *_call(original_types),
        ('h', 0x0007, 0xBC04), ('b', 14, 'copy'),
        ('label', 'target_types'), ('h', 0xBC04, 0x0010), ('b', 14, 'read_types'),
        ('label', 'own_types'), ('h', 0xBC04, 0x0028),
        ('label', 'read_types'), ('h', 0x3021, 0x7807, 0x7841, 0x0209, 0x430F),
        ('label', 'copy'), ('ldr', 0, 0x02024064), ('h', 0x4680, 0x2400),
        ('label', 'loop'), ('h', 0x1928, 0x1911, 0x7809, 0x7001, 0x3401, 0x2C24), ('b', 3, 'loop'),
        ('h', 0x0028, 0x3021, 0x7007, 0x0A39, 0x7041),
        *_jump(0x0805217F), ('label', 'call'), ('h', 0x4718),
    ])


def _programs(active, original_types, tar_shot=0):
    return {
        PROTEAN: _type_test(active, ONLY_TYPE, 1),
        COLOR_CHANGE: _type_test(active, TYPE_TEST, 1),
        ADDED_TYPE: _type_test(active, TYPE_TEST, 1),
        ROOST: _type_test(active, TYPE_TEST, 0),
        SOAK: _command(active, TARGET, 0x09D65ED1, 'argument'),
        REFLECT: _command(active, ATTACKER, 0x09D628A9, 'reflect'),
        CONVERSION: _command(active, ATTACKER, 0x09D6463D, 'argument'),
        CAMOUFLAGE: _command(active, ATTACKER, 0x080560BD, 'camouflage'),
        TAR_SHOT: _tar_shot(active, tar_shot),
        REMOVE_TYPE: _remove_type(active),
        TRANSFORM_GATE: _transform_gate(active),
        TRANSFORM: _transform(active, original_types),
    }


def _hook(site, at):
    if site in RELATIVE:
        return _bl(GBA_BASE + site, at)
    if site in ABSOLUTE:
        return struct.pack('<HHI', 0x4B00, 0x4718, at + 1)
    return struct.pack('<I', at + 1)


def _check(rom, site, code, active):
    before = BEFORE[site]
    raw = rom.read(site, len(before))
    if site in RELATIVE:
        at = _bl_target(GBA_BASE + site, raw)
    else:
        at = GBA_BASE + rom.pointer(site + 4 if site in ABSOLUTE else site) - 1
    offset = at - GBA_BASE
    candidates = (code, _type_test(active, TYPE_TEST, 1, color_change=True)) if site == COLOR_CHANGE else (code,)
    if raw != _hook(site, at) or not any(
            (offset, offset + len(candidate)) in rom.allocations and rom.read(offset, len(candidate)) == candidate
            for candidate in candidates):
        raise RomError(f'Terastal type lock at {site:#x} differs')
    return at


def original_bytes(rom, start, data, sites):
    changed = [(site, BEFORE[site]) for site in sites
               if start <= site <= start + len(data) - len(BEFORE[site])
               and data[site - start:site - start + len(BEFORE[site])] != BEFORE[site]]
    if not changed:
        return data
    core = native_terastal.routes(rom)
    if core:
        active = core['active_type']
        programs = _programs(active, core['original_types'])
        data = bytearray(data)
        for site, before in changed:
            _check(rom, site, programs[site], active)
            index = site - start
            data[index:index + len(before)] = before
    return data


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Terastal type lock requires the verified source fingerprint')
    for site, before in BEFORE.items():
        if rom.source[site:site + len(before)] != before:
            raise RomError(f'Terastal type lock original path at {site:#x} differs')
        if not rom._writable(site, site + len(before)):
            rom.authorize(site, site + len(before), 'Preserve active Terastal types')


def routes(rom):
    if all(rom.read(site, len(before)) == before for site, before in BEFORE.items()):
        return {}
    core = native_terastal.routes(rom)
    if not core:
        raise RomError('Terastal type lock requires the complete battle state')
    active = core['active_type']
    return {site: _check(rom, site, code, active) for site, code in _programs(
        active, core['original_types'], GBA_BASE + rom.pointer(TAR_SHOT + 4) - 1).items()}


def validate(project):
    try:
        routes(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project, active_type, original_types):
    rom = project.rom
    authorize(rom)
    core = native_terastal.routes(rom)
    if (not core or (active_type, original_types) != (core['active_type'], core['original_types'])
            or routes(rom)):
        raise RomError('Terastal type lock requires an unmodified native path and complete battle state')
    programs = _programs(active_type, original_types)
    with rom.transaction('Lock active Terastal types in native type changes'):
        placed = {}
        for site, code in programs.items():
            if code not in placed:
                lower = site + 4 - 0x400000 if site in RELATIVE else 0
                upper = min(len(rom.data), site + 4 + 0x400000) if site in RELATIVE else len(rom.data)
                placed[code] = GBA_BASE + _allocate_best(rom, len(code), lower, upper)
                payload = _tar_shot(active_type, placed[code]) if site == TAR_SHOT else code
                rom.write(placed[code] - GBA_BASE, payload)
            rom.write(site, _hook(site, placed[code]))
        return routes(rom)


def install_next93_color_change(project):
    rom = project.rom
    authorize(rom)
    installed = routes(rom)
    if not installed or installed[COLOR_CHANGE] != installed[ADDED_TYPE]:
        raise RomError('Color Change requires the shared next92 type check')
    active = native_terastal.routes(rom)['active_type']
    code = _type_test(active, TYPE_TEST, 1, color_change=True)
    with rom.transaction('Prevent Color Change from adopting the Stellar type'):
        at = _allocate_best(rom, len(code), COLOR_CHANGE + 4 - 0x400000,
                            min(len(rom.data), COLOR_CHANGE + 4 + 0x400000))
        rom.write(at, code)
        rom.write(COLOR_CHANGE, _hook(COLOR_CHANGE, GBA_BASE + at))
        if routes(rom)[COLOR_CHANGE] != GBA_BASE + at:
            raise RomError('Color Change hook did not validate')
    return {'hook': COLOR_CHANGE, 'runtime': at, 'bytes': len(code)}
