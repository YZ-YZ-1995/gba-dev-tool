"""Strict in-place 0x134 -> 0x148 battle heap upgrade for stat-copy groups.

The first 0x134 bytes retain their previous ownership. Byte 0x131 is the
stat-copy dispatch mode; Paradox owns 0x132..0x133. Four packed queues occupy
0x134..0x143, and four saved native globals occupy 0x144..0x147.
"""
import struct

from . import battle_party_tail as tail
from . import native_syrup_bomb_storage as previous
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

SIZE, MODE, QUEUES, CONTEXT = 0x148, 0x131, 0x134, 0x144


def entry():
    program = previous.entry()
    if len(program) != 32 or program[:4] != bytes.fromhex('9a204000'):
        raise RomError('Stat-copy storage requires the exact previous 0x134 stub')
    return bytes.fromhex('a420')+program[2:]


def _owned(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Stat-copy storage source fingerprint differs')
    raw = rom.read(tail.HOOK, 8)
    if raw in (tail.SOURCE_BEFORE, tail.BEFORE):
        return None
    at = struct.unpack_from('<I', raw, 4)[0]-GBA_BASE-1
    if (at < 0 or at & 3 or raw != tail.hook(at)
            or (at, at+32) not in rom.allocations):
        raise RomError('Stat-copy storage hook or complete owned stub differs')
    program = rom.read(at, 32)
    if program not in (tail.entry(), previous.entry(), entry()):
        from .native_cud_chew import storage_size
        size = storage_size(rom)
        if not size:
            raise RomError('Stat-copy storage complete allocation program differs')
        return at, size
    # This is deliberately independent of tail.approved_extension and of the
    # previous approved_storage helper, avoiding recursive compatibility checks.
    tail._dependencies(rom)
    return at, {tail.entry(): tail.SIZE, previous.entry(): previous.SIZE, entry(): SIZE}[program]


def approved_storage(rom):
    owned = _owned(rom)
    return owned is not None and owned[1] >= SIZE


def authorize(rom):
    _owned(rom)


def validate(project):
    try:
        _owned(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Stat-copy storage: '+str(error)}]


def install(project):
    rom = project.rom
    owned = _owned(rom)
    if owned is None or owned[1] != previous.SIZE:
        raise RomError('Stat-copy storage requires the complete owned 0x134 tail')
    at = owned[0]
    with rom.transaction('Extend the existing battle tail for exact stat-copy groups'):
        rom.write(at, entry())
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': at, 'code_bytes': 32, 'new_rom_allocations': 0,
            'battle_struct_size': SIZE, 'extra_heap_bytes': SIZE-previous.SIZE,
            'mode_offset': MODE, 'queue_offset': QUEUES, 'context_offset': CONTEXT,
            'preserved_paradox_offsets': [0x132, 0x133]}
