"""Apply the native hit and Substitute gates to attack-based status cures."""

import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


HOOK = 0x1D56068
BEFORE = bytes.fromhex('002b01d000f0d7fb')
HIT_RESULT = 0x0202427C
NO_EFFECT = 0x29
RESUME, SKIP = 0x09D56070, 0x09D5681E
MOVES = (265, 358, 627)  # Smelling Salts, Wake-Up Slap, Sparkling Aria
DEPENDENCIES = ((HOOK - 2, HOOK), (HOOK + len(BEFORE), 0x1D560D2),
                (0x1D562CC, 0x1D562D0), (SKIP - GBA_BASE, 0x1D56834))
BREAK_HOOK, BREAK_BRANCH = 0x1D549F8, 0x1D549BE
BREAK_BEFORE, BRANCH_BEFORE, BRANCH_AFTER = (bytes.fromhex(raw) for raw in
    ('002b00d003e19748', '1ed1', '1bd1'))
SCRIPT, CURRENT_MOVE = 0x02024214, 0x020241EA
HIT_CONTINUE, FADE = 0x09D060D2, 0x082DB6FB
# Native post-damage commands, followed by a goto to the native MoveEnd commands.
HIT_TAIL = bytes.fromhex('0d1240000f124000151900000000000028')
MOVE_END = bytes.fromhex('2e88440202004900003d')
GOTO_POINTER_SIZE, MOVE_END_COMMAND_OFFSET = 4, 6
BREAK_DEPENDENCIES = ((0x1D5499C, BREAK_BRANCH), (BREAK_BRANCH+2, BREAK_HOOK),
                      (BREAK_HOOK+8, 0x1D54A06), (0x1D4B018, 0x1D4B04E),
                      (0x1D54C06, 0x1D54C26))


def entry(move_end=None):
    # r3 retains the original substitute check. The next native move effect
    # uses these result bits for misses, failures and immunity.
    substitute = [] if move_end is None else [
        ('ldr', 3, SCRIPT), ('h', 0x681B), ('ldr', 2, move_end),
        ('h', 0x4293), ('b', 0, 'skip'),
    ]
    return _assemble([
        ('h', 0x2B00), ('b', 1, 'skip'), ('ldr', 3, HIT_RESULT),
        ('h', 0x781A, 0x2300 | NO_EFFECT, 0x421A), ('b', 1, 'skip'),
        *substitute,
        ('ldr', 3, RESUME | 1), ('h', 0x4718),
        ('label', 'skip'), ('ldr', 3, SKIP | 1), ('h', 0x4718),
    ])


def _break_entry(return_script):
    # Both native paths retain r6 as this target's DisableStruct.
    # Leave the original fade script on top of the battle script stack.
    # The alternate return address belongs only to the hit being resolved.
    return _assemble([
        ('h', 0x7AB3, 0x2B00), ('b', 1, 'intact'),
        ('ldr', 3, SCRIPT), ('h', 0x681B), ('ldr', 0, HIT_CONTINUE),
        ('h', 0x4283), ('b', 1, 'native'),
        ('ldr', 3, CURRENT_MOVE), ('h', 0x881B), ('ldr', 0, MOVES[0]),
        ('h', 0x4283), ('b', 0, 'redirect'), ('ldr', 0, MOVES[1]),
        ('h', 0x4283), ('b', 1, 'native'),
        ('label', 'redirect'), ('ldr', 0, return_script), ('ldr', 1, FADE),
        *_call(0x09D4B018), *_jump(0x09D54A04),
        ('label', 'native'), ('ldr', 0, FADE), *_jump(0x09D54A00),
        ('label', 'intact'), *_jump(0x09D54C06),
        ('label', 'call'), ('h', 0x4718),
    ])


def _with_substitute(offset):
    start = GBA_BASE + offset + len(entry(0))
    move_end = start + len(HIT_TAIL) + GOTO_POINTER_SIZE
    return entry(move_end + MOVE_END_COMMAND_OFFSET) + HIT_TAIL + struct.pack('<I', move_end) + MOVE_END, start


def patch(offset):
    return struct.pack('<HHI', 0x4A00, 0x4710, GBA_BASE + offset + 1)


def authorize(rom):
    end = HOOK + len(BEFORE)
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:end] != BEFORE
            or rom.source[BREAK_HOOK:BREAK_HOOK+8] != BREAK_BEFORE
            or rom.source[BREAK_BRANCH:BREAK_BRANCH+2] != BRANCH_BEFORE):
        raise RomError('Status cure on hit requires the verified native effect handler')
    if not rom._writable(HOOK, end):
        rom.authorize(HOOK, end, 'Apply the hit gate to native attack-based status cures')
    for at, size in ((BREAK_HOOK, 8), (BREAK_BRANCH, 2)):
        if not rom._writable(at, at+size):
            rom.authorize(at, at+size, 'Reuse native Substitute fade for status cure attacks')


def _dependencies(rom):
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Native attack-based status cure dependency differs at {start:#x}')


def _break_dependencies(rom):
    for start, end in BREAK_DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Native Substitute fade dependency differs at {start:#x}')
    for start, data in ((HIT_CONTINUE-GBA_BASE, HIT_TAIL+struct.pack('<I', 0x082D8A4E)),
                        (0x2D8A4E, MOVE_END), (FADE-GBA_BASE, bytes.fromhex('450002000000001081003c'))):
        if rom.source[start:start+len(data)] != data or rom.read(start, len(data)) != data:
            raise RomError(f'Native Substitute battle script differs at {start:#x}')


def _stock_break(rom):
    return rom.read(BREAK_HOOK, 8) == BREAK_BEFORE and rom.read(BREAK_BRANCH, 2) == BRANCH_BEFORE


def _break_owner(rom, return_script):
    _break_dependencies(rom)
    offset = rom.pointer(BREAK_HOOK+4)-1
    entry = _break_entry(return_script)
    if (offset & 3 or (offset, offset+len(entry)) not in rom.allocations
            or rom.read(offset, len(entry)) != entry or rom.read(BREAK_HOOK, 8) != hook(offset)
            or rom.read(BREAK_BRANCH, 2) != BRANCH_AFTER):
        raise RomError('Native attack-based status cure Substitute owner differs')
    return offset


def _owner(rom):
    _dependencies(rom)
    offset = rom.pointer(HOOK + 4) - 1
    if _stock_break(rom):
        payload = entry()
    else:
        payload, return_script = _with_substitute(offset)
        _break_owner(rom, return_script)
    if (offset & 3 or (offset, offset + len(payload)) not in rom.allocations
            or rom.read(HOOK, len(BEFORE)) != patch(offset) or rom.read(offset, len(payload)) != payload):
        raise RomError('Native attack-based status cure owner differs')
    return offset


def approved_references(rom):
    try:
        references = {HOOK + 4: GBA_BASE + _owner(rom) + 1}
        if not _stock_break(rom):
            references[BREAK_HOOK+4] = GBA_BASE + rom.pointer(BREAK_HOOK+4)
        return references
    except (RomError, struct.error):
        return {}


def native_dependency_hooks(rom):
    """Expose original HP-dispatch bytes only for the fully verified upgrade."""
    if _stock_break(rom):
        return ()
    _owner(rom)
    return ((BREAK_BRANCH, BRANCH_BEFORE), (BREAK_HOOK, BREAK_BEFORE))


def validate(project):
    rom = project.rom
    if rom.read(HOOK, len(BEFORE)) == BEFORE:
        if _stock_break(rom):
            return []
        return [{'severity': 'error', 'message': 'Attack-based status cure: unexpected Substitute hook'}]
    try:
        _owner(rom)
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Attack-based status cure: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, len(BEFORE)) != BEFORE or not _stock_break(rom):
        raise RomError('Attack-based status cure requires the untouched native hook')
    _dependencies(rom)
    payload = entry()
    with rom.transaction('Require a hit before attack-based status cures'):
        offset = _allocate_best(rom, len(payload), 0, len(rom.source))
        rom.write(offset, payload)
        rom.write(HOOK, patch(offset))
        _owner(rom)
    return {'moves': list(MOVES), 'routine': offset, 'allocated_bytes': len(payload), 'extra_ram': 0}


def upgrade_substitute(project):
    rom = project.rom
    authorize(rom)
    previous = _owner(rom)
    if not _stock_break(rom):
        raise RomError('Substitute status-cure upgrade is already installed')
    _break_dependencies(rom)
    with rom.transaction('Keep the target status when a cure attack only breaks Substitute'):
        payload, position = _with_substitute(0)
        offset = _allocate_best(rom, len(payload), 0, len(rom.source))
        payload, position = _with_substitute(offset)
        breaking = _break_entry(position)
        break_offset = _allocate_best(rom, len(breaking), 0, len(rom.source))
        rom.write(offset, payload)
        rom.write(break_offset, breaking)
        rom.write(BREAK_BRANCH, BRANCH_AFTER)
        rom.write(BREAK_HOOK, hook(break_offset))
        rom.write(HOOK, patch(offset))
        rom.release(previous, previous+len(entry()))
        _owner(rom)
    return {'moves': list(MOVES[:2]), 'routine': offset, 'break_routine': break_offset,
            'allocated_bytes': len(payload)+len(breaking), 'extra_ram': 0}
