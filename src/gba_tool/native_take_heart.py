"""Count Take Heart's status cure as success and apply its Scarlet/Violet PP."""

import hashlib
import struct

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


TAKE_HEART, OLD_PP, PP = 928, 10, 15
HOOK, EFFECT_REF = 0x1D06642, 0x1D048A4
OLD_SCRIPT, MOVE_END = 0x09D06631, 0x082D8A4E
RESUME = GBA_BASE + HOOK + 5
OLD_BODY = bytes.fromhex('83c90098013a838900831c00411a9f2d0841f65fd009284e8a2d08')
STAT_CHECK_FAILURE_POINTER = 13


def script(at):
    # This entry still follows the full original attack-canceler. Read status
    # before the original cure runs, so a wake-up before acting does not count.
    body = bytearray(OLD_BODY)
    struct.pack_into('<I', body, STAT_CHECK_FAILURE_POINTER, MOVE_END)
    cure = GBA_BASE + at + 20
    return (struct.pack('<BBII', 0x1C, 1, 0xFFFFFFFF, cure) + OLD_BODY[:5]
            + struct.pack('<BI', 0x28, RESUME) + body)


def hook(at):
    return struct.pack('<BI', 0x28, GBA_BASE + at)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(OLD_BODY)] != OLD_BODY
            or struct.unpack_from('<I', rom.source, EFFECT_REF)[0] != OLD_SCRIPT):
        raise RomError('Take Heart requires the verified native effect script')
    if not rom._writable(HOOK, HOOK + 5):
        rom.authorize(HOOK, HOOK + 5, 'Take Heart counts its successful status cure')


def _dependencies(rom):
    for start, end in ((EFFECT_REF, EFFECT_REF + 4), (OLD_SCRIPT - GBA_BASE, HOOK),
                       (HOOK + 5, HOOK + len(OLD_BODY)), (MOVE_END - GBA_BASE, 0x2D8A59)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Take Heart native dependency differs at {start:#x}')


def _owner(rom):
    _dependencies(rom)
    at = rom.pointer(HOOK + 1)
    payload = script(at)
    if ((at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload
            or rom.read(HOOK, 5) != hook(at)):
        raise RomError('Take Heart cure branch is not completely installed')
    return at


def approved_references(rom):
    try:
        at = _owner(rom)
        return {HOOK + 1: GBA_BASE + at, at + 6: GBA_BASE + at + 20, at + 16: RESUME,
                at + 33: MOVE_END, at + 38: 0x09D05FF6, at + 43: MOVE_END}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if rom.read(HOOK, 5) == OLD_BODY[:5]:
        return []
    try:
        _owner(rom)
        moves = rom.pointer(0x1CC)
        if rom.read(moves + TAKE_HEART * 12 + 4, 1) != bytes([PP]):
            raise RomError('Take Heart PP differs from the pinned value')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Take Heart: {error}'}]


def _verify_rules():
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise RomError('Take Heart requires the pinned move rules')
    definition = data.split(b'[MOVE_TAKE_HEART]', 1)[1].split(b'\n    [MOVE_', 1)[0]
    if b'.pp = B_UPDATED_MOVE_DATA >= GEN_9 ? 15 : 10,' not in definition:
        raise RomError('Take Heart PP rule differs')


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    _verify_rules()
    if rom.read(HOOK, 5) != OLD_BODY[:5]:
        raise RomError('Take Heart requires the original status cure branch')
    row = project.adapter.get_record('moves', TAKE_HEART)
    if row['name'].strip() != '勇气填充' or row['pp'] != OLD_PP:
        raise RomError('Take Heart identity or PP differs')
    if rom.read(rom.pointer(0x1CC) + 12 * TAKE_HEART, 1) != b'\xD7':
        raise RomError('Take Heart move no longer uses its reviewed effect script')
    size = len(script(0))
    with rom.transaction('Fix Take Heart cure success and restore its Gen 9 PP'):
        at = _allocate_best(rom, size, 0, len(rom.source))
        rom.write(at, script(at))
        rom.write(HOOK, hook(at))
        project.adapter.update_record('moves', TAKE_HEART, {'pp': PP})
        if issues := validate(project):
            raise RomError(issues[0]['message'])
    return {'take_heart_script': at, 'script_bytes': size, 'extra_ram': 0,
            'pp': PP}
