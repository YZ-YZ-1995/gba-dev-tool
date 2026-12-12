"""Restore spent Booster Energy after battle and use the native rare held slot."""

import struct

from . import native_booster_protection as protection, native_paradox_abilities as paradox
from .armor_tail import _bl, _bl_target
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


ITEM = paradox.ITEM
CAPTURE_FIELD, CAPTURE = 0x1D774E0, 0x09D613ED
SWITCH_COMPLETE, CONTROLLER_BUSY = 0x4DD88, 0x02024068
SWITCH_BEFORE = bytes.fromhex('28680230286001b0')
BATTLE, FLAGS, POSITIONS, PARTY_INDEX = 0x02024218, 0x02022FEC, 0x02024076, 0x0202406E
TARGET, GET_BATTLER_MON, SET_MON_DATA = 0x0202420C, 0x09D66BE9, 0x0806ACAD
ORIGINAL_ITEMS, RESTORE_MASK = 0xFA, 0x106
SOURCE_CAPTURE = struct.pack('<I', CAPTURE)
DEPENDENCIES = (
    (0x1D49264, 0x1D4928A),  # Initial player items copied to the battle struct.
    (0x1D495CE, 0x1D49612),  # Native cleanup restores the slots marked in this mask.
    (0x1D613EC, 0x1D61436),  # Captured mon is copied to the party or PC.
    (0x1D66BE8, 0x1D66C04),  # Resolve the actual enemy party record.
)


def _recovery(consume):
    # r0 is the actual battler that just consumed Booster Energy. Mark its
    # original player-party slot using the existing battle cleanup bitmask.
    return _assemble([
        ('h', 0xB511, 0x0004), ('ldr', 3, FLAGS), ('h', 0x7819, 0x2302, 0x4219),
        ('b', 1, 'consume'), ('ldr', 2, POSITIONS), ('h', 0x5C11, 0x2301, 0x4219),
        ('b', 1, 'consume'), ('h', 0x0060), ('ldr', 3, PARTY_INDEX), ('h', 0x5A1B, 0x2B05),
        ('b', 8, 'consume'), ('ldr', 2, BATTLE), ('h', 0x6812, 0x0010, 0x3000 | ORIGINAL_ITEMS,
        0x0059, 0x5A41), ('ldr', 0, ITEM), ('h', 0x4281), ('b', 1, 'consume'),
        ('ldr', 0, RESTORE_MASK), ('h', 0x5C11, 0x2401, 0x409C, 0x4321, 0x5411),
        ('label', 'consume'), ('h', 0xBC11, 0xBC08, 0x469E), ('ldr', 3, consume), ('h', 0x4718),
    ])


def _give_caught(item_pointer):
    # Restore before the original capture command copies the mon into the
    # player's party or storage. The current target's bit identifies item use.
    return _assemble([
        ('h', 0xB510), ('ldr', 4, TARGET), ('h', 0x7824, 0x2C03), ('b', 8, 'stock'),
        ('ldr', 2, BATTLE), ('h', 0x6812), ('ldr', 3, paradox.STATE),
        ('h', 0x5AD2, 0x00A1, 0x40CA, 0x2308, 0x421A), ('b', 0, 'stock'),
        ('h', 0x0020), *_call(GET_BATTLER_MON), ('h', 0x210C), ('ldr', 2, item_pointer),
        *_call(SET_MON_DATA),
        ('label', 'stock'), ('h', 0xBC10, 0xBC08, 0x469E), ('ldr', 3, CAPTURE), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _capture_payload(at):
    return _give_caught(GBA_BASE + at + len(_give_caught(0))) + struct.pack('<I', ITEM)


def _switch_payload(sync, *, legacy=False):
    # The successful native tail advances beyond hazards and switch effects.
    # Advance first so a nested Symbiosis script can return to the right command.
    body = [
        ('h', 0x6828, 0x3002, 0x6028), ('ldr', 0, CONTROLLER_BUSY),
        ('h', 0x6800, 0x2800), ('b', 1, 'resume'), *_call(sync),
        ('label', 'resume'),
    ]
    if legacy:
        return _assemble([
            *body, ('h', 0xB001),
            ('ldr', 3, GBA_BASE + SWITCH_COMPLETE + 9), ('h', 0x4718),
            ('label', 'call'), ('h', 0x4718),
        ])
    return _assemble([
        ('h', 0xB500), *body, ('h', 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def _switch_hook(at, *, legacy=False):
    if legacy:
        return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)
    # Hazards, abilities, and berries can jump directly to the shared ADD SP.
    return _bl(SWITCH_COMPLETE, at) + bytes.fromhex('c046') + SWITCH_BEFORE[6:]


def _owned(rom, at, program):
    return at >= 0 and not at & 3 and (at, at + len(program)) in rom.allocations and rom.read(at, len(program)) == program


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[CAPTURE_FIELD:CAPTURE_FIELD + 4] != SOURCE_CAPTURE:
        raise RomError('Booster Energy recovery requires the original native capture command')
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Booster Energy native recovery dependency differs at {start:#x}')


def _capture_owner(rom):
    at = rom.pointer(CAPTURE_FIELD) - 1
    if rom.read(CAPTURE_FIELD, 4) != struct.pack('<I', GBA_BASE + at + 1) or not _owned(rom, at, _capture_payload(at)):
        raise RomError('Booster Energy native capture owner differs')
    return at


def _switch_owner(rom, owners):
    for start, end in ((0x4DAAC, SWITCH_COMPLETE), (SWITCH_COMPLETE + 8, 0x4DDA8)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Booster Energy native switch completion dependency differs at {start:#x}')
    hook = rom.read(SWITCH_COMPLETE, 8)
    legacy = hook[:4] == bytes.fromhex('004b1847')
    at = rom.pointer(SWITCH_COMPLETE + 4) - 1 if legacy else _bl_target(SWITCH_COMPLETE, hook[:4])
    payload = _switch_payload(GBA_BASE + owners['sync_all'] + 1, legacy=legacy)
    if hook != _switch_hook(at, legacy=legacy) or not _owned(rom, at, payload):
        raise RomError('Booster Energy native switch completion owner differs')
    return at, legacy


def _operand(owners, program):
    item_consume = struct.pack('<I', GBA_BASE + owners['consume'] + 1)
    at = program.find(item_consume)
    if at < 0 or at & 3 or program.count(item_consume) != 1:
        raise RomError('Booster Energy native consumption operand differs')
    return at


def approved_sync(rom, owners, stock):
    """Accept the exact Paradox sync payload with one reviewed literal changed."""
    offset = _operand(owners, stock)
    start = owners['sync_all']
    wrapper = rom.pointer(start + offset) - 1
    _dependencies(rom)
    _capture_owner(rom)
    replacement = struct.pack('<I', GBA_BASE + wrapper + 1)
    return (_owned(rom, wrapper, _recovery(GBA_BASE + owners['consume'] + 1))
            and rom.read(start, len(stock)) == stock[:offset] + replacement + stock[offset + 4:])


def _items(project, held_item):
    for ident in protection.SPECIES:
        row = project.adapter.get_record('species', ident)
        if row['items'] != [0, held_item] or set(row['abilities']) not in ({paradox.PROTO}, {paradox.QUARK}):
            raise RomError(f'Booster Energy wild row differs for species {ident}')


def authorize(rom):
    _dependencies(rom)
    if rom.source[SWITCH_COMPLETE:SWITCH_COMPLETE + 8] != SWITCH_BEFORE:
        raise RomError('Booster Energy requires the original native switch completion')
    if not rom._writable(CAPTURE_FIELD, CAPTURE_FIELD + 4):
        rom.authorize(CAPTURE_FIELD, CAPTURE_FIELD + 4, 'Restore the captured wild held Booster Energy')
    if not rom._writable(SWITCH_COMPLETE, SWITCH_COMPLETE + 8):
        rom.authorize(SWITCH_COMPLETE, SWITCH_COMPLETE + 8, 'Activate Booster Energy after native switch effects')


def validate(project):
    rom = project.rom
    try:
        switch_installed = rom.read(SWITCH_COMPLETE, 8) != SWITCH_BEFORE
        if rom.read(CAPTURE_FIELD, 4) == SOURCE_CAPTURE:
            if switch_installed:
                raise RomError('Booster Energy switch completion requires post-battle recovery')
            return []
        _dependencies(rom)
        owners = paradox._runtime(rom)
        if not approved_sync(rom, owners, paradox.programs(owners)['sync_all']):
            raise RomError('Booster Energy post-battle recovery wrapper differs')
        _, legacy = _switch_owner(rom, owners) if switch_installed else (None, False)
        _items(project, ITEM)
        if legacy:
            return [{'severity': 'warning', 'message': 'Archived Booster Energy switch hook can interrupt entry effects'}]
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Booster Energy recovery: {error}'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(CAPTURE_FIELD, 4) != SOURCE_CAPTURE:
        raise RomError('Booster Energy capture command is already modified')
    paradox.approved_native_dependency(rom)
    owners = paradox._runtime(rom)
    stock = paradox.programs(owners)['sync_all']
    operand = _operand(owners, stock)
    _items(project, 0)
    with rom.transaction('Restore Booster Energy after battle and grant it as a rare wild item'):
        payload = _recovery(GBA_BASE + owners['consume'] + 1)
        wrapper = _allocate_best(rom, len(payload), 0, len(rom.data))
        capture = _allocate_best(rom, len(_capture_payload(0)), 0, len(rom.data))
        rom.write(capture, _capture_payload(capture))
        rom.write(CAPTURE_FIELD, struct.pack('<I', GBA_BASE + capture + 1))
        rom.write(wrapper, payload)
        rom.write(owners['sync_all'] + operand, struct.pack('<I', GBA_BASE + wrapper + 1))
        for ident in protection.SPECIES:
            project.adapter.update_record('species', ident, {'items': [0, ITEM]})
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'wild_rare_species': list(protection.SPECIES), 'recovery_wrapper': wrapper, 'capture_wrapper': capture}


def install_switch_in(project):
    rom = project.rom
    authorize(rom)
    issues = [issue for issue in validate(project) if issue['severity'] == 'error']
    if issues:
        raise RomError(issues[0]['message'])
    if rom.read(CAPTURE_FIELD, 4) == SOURCE_CAPTURE:
        raise RomError('Booster Energy switch effects require installed recovery')
    owners = paradox._runtime(rom)
    if rom.read(SWITCH_COMPLETE, 8) != SWITCH_BEFORE and not _switch_owner(rom, owners)[1]:
        raise RomError('Booster Energy switch completion is already installed')
    payload = _switch_payload(GBA_BASE + owners['sync_all'] + 1)
    with rom.transaction('Activate held Booster Energy without replacing the native switch epilogue'):
        at = _allocate_best(rom, len(payload), 0, SWITCH_COMPLETE + 4 + (1 << 22))
        rom.write(at, payload)
        rom.write(SWITCH_COMPLETE, _switch_hook(at))
        _switch_owner(rom, owners)
    return {'switch_completion': SWITCH_COMPLETE, 'runtime': at, 'runtime_bytes': len(payload)}
