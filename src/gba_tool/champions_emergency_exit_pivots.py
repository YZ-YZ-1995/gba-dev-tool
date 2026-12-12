"""Keep a damaging pivot after its target's Emergency Exit or Wimp Out."""

import struct

from .champions_eject_button_pivots import CURRENT_MOVE, MOVES, STOCK_TAIL, SWITCH_TAIL
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


FIELD = 0x1D47C08
STOCK_ABILITY, STOCK_CHOOSER = 0x09D076BD, 0x09D0767C
ATTACKER, SWITCHER = 0x0202420B, 0x0202448B
BEFORE = struct.pack('<I', STOCK_ABILITY)
ANNOUNCE = bytes.fromhex('83c200005d76d009835b000f5d76d009416f6dd009450f24000000000a')
CHOOSE = bytes.fromhex('500f5d76d009e20f3a510f02')
OLD_JUMP = struct.pack('<BI', 0x28, STOCK_CHOOSER)
DEPENDENCIES = (
    (0x1D47962, 0x1D47970),  # Select the ability's native switch script.
    (0x1D045D4, 0x1D045D8),  # Effect 0x23: damaging hit and the user's switch.
    (0x1D05AB5, 0x1D05B3A),  # Native pivot checks and chooser.
    (0x1D07649, 0x1D0768D),  # Shared cancellation, switch and item chooser.
    (0x1D076BD, 0x1D076DF),  # Own activation, text and jump to the chooser.
    (0x1D771C0, 0x1D771C4),  # goto
    (0x1D771C8, 0x1D771CC),  # jumpifhalfword
    (0x1D771D0, 0x1D771D4),  # jumpifarrayequal
)


def program():
    # Champions on-console tests: https://www.smogon.com/forums/posts/11136512/
    # When the pivot user itself switches because of its Ability, keep the
    # native cancellation so the pivot cannot prompt that battler to switch twice.
    self_switch = struct.pack('<BIIBI', 0x2C, ATTACKER, SWITCHER, 1, STOCK_CHOOSER)
    keep_pivot = b''.join(struct.pack('<BBIHI', 0x2A, 0, CURRENT_MOVE, move, SWITCH_TAIL)
                          for move in MOVES)
    return ANNOUNCE + self_switch + CHOOSE + keep_pivot + struct.pack('<BI', 0x28, STOCK_TAIL)


def _dependencies(rom):
    start = STOCK_ABILITY - GBA_BASE
    chooser = STOCK_CHOOSER - GBA_BASE
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD:FIELD+4] != BEFORE
            or rom.source[start:start+len(ANNOUNCE+OLD_JUMP)] != ANNOUNCE+OLD_JUMP
            or rom.source[chooser:chooser+len(CHOOSE)] != CHOOSE):
        raise RomError('Champions Emergency Exit requires the verified native ability switch')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Emergency Exit native switch dependency differs at {start:#x}')


def authorize(rom):
    _dependencies(rom)
    if not rom._writable(FIELD, FIELD+4):
        rom.authorize(FIELD, FIELD+4, 'Champions Emergency Exit hit pivots')


def _owner(rom):
    _dependencies(rom)
    start = rom.pointer(FIELD)
    payload = program()
    if (start % 4 or (start, start+len(payload)) not in rom.allocations
            or rom.read(start, len(payload)) != payload):
        raise RomError('Champions Emergency Exit pivot script differs')
    return start


def approved_references(rom):
    try:
        return {} if rom.read(FIELD, 4) == BEFORE else {FIELD: GBA_BASE+_owner(rom)}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(FIELD, 4) != BEFORE:
            _owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(FIELD, 4) != BEFORE:
        raise RomError('Emergency Exit native script producer has already changed')
    stats = project.adapter.move_offset('stats')
    for move in MOVES:
        row = rom.read(stats+move*12, 12)
        if row[0] != 0x23 or not row[1] or row[6] != 0:
            raise RomError(f'Emergency Exit requires native single-target damaging pivot {move}')
    payload = program()
    with rom.transaction('Keep hit pivots after Emergency Exit switches their target'):
        start = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(start, payload)
        rom.write_pointer(FIELD, start)
        _owner(rom)
    return {'abilities': [338, 82], 'moves': list(MOVES), 'script': start, 'runtime_bytes': len(payload)}
