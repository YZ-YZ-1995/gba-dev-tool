"""Upgrade the exact owned battle tail allocation from 0x130 to 0x134.

The single packed source-battler byte at 0x130 accompanies Syrup Bomb's timers
in 0x12E bits 4..11. Bytes 0x131..0x133 remain reserved. The original owned
32-byte allocation stub is changed in place; its hook and ROM owner do not move.
"""
import struct

from . import battle_party_tail as tail
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

SIZE, SOURCES = 0x134, 0x130


def entry():
    previous = tail.entry()
    if len(previous) != 32 or previous[:4] != bytes.fromhex('98204000'):
        raise RomError('Syrup Bomb storage requires the exact original tail stub')
    return bytes.fromhex('9a20')+previous[2:]


def _owned(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Syrup Bomb storage source fingerprint differs')
    raw = rom.read(tail.HOOK, 8)
    if raw in (tail.SOURCE_BEFORE, tail.BEFORE):
        return None
    at = struct.unpack_from('<I', raw, 4)[0]-GBA_BASE-1
    if (at < 0 or at & 3 or raw != tail.hook(at)
            or (at, at+32) not in rom.allocations):
        raise RomError('Syrup Bomb storage hook or complete owned 32-byte stub differs')
    program = rom.read(at, 32)
    if program not in (tail.entry(), entry()):
        from .native_stat_copy_storage import approved_storage as approved_expanded_storage
        if not approved_expanded_storage(rom):
            raise RomError('Syrup Bomb storage allocation payload or size differs')
        return at, True
    # Do not call approved_extension: its owner accepts this helper in turn.
    tail._dependencies(rom)
    return at, program == entry()


def approved_storage(rom):
    owned = _owned(rom)
    return owned is not None and owned[1]


def authorize(rom):
    # The existing hook and owned allocation retain their existing permissions.
    _owned(rom)


def validate(project):
    try:
        _owned(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Syrup Bomb storage: '+str(error)}]


def install(project):
    rom = project.rom
    owned = _owned(rom)
    if owned is None or owned[1]:
        raise RomError('Syrup Bomb storage requires the complete owned 0x130 tail')
    at = owned[0]
    with rom.transaction('Extend the existing native battle tail for Syrup Bomb source identities'):
        rom.write(at, entry())
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': at, 'code_bytes': 32, 'new_rom_allocations': 0,
            'battle_struct_size': SIZE, 'extra_heap_bytes': SIZE-tail.SIZE,
            'source_packed_offset': SOURCES, 'reserved_offsets': [0x131,0x132,0x133]}
