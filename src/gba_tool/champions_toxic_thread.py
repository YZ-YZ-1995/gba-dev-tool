"""Reuse the native two-stage speed drop for Champions Toxic Thread."""
import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

MOVE = 635
ORIGINAL = bytes.fromhex('b50003641400000016930208')
CHAMPIONS = bytes.fromhex('b50003641400000016a30208')


def recognize(rom, index, row):
    return (index == MOVE and rom.sha256 == VERIFIED_SHA256
            and rom.source[0x1d863b9 + MOVE * 12:0x1d863b9 + (MOVE + 1) * 12] == ORIGINAL
            and row == CHAMPIONS)


def install(project):
    rom = project.rom
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '毒丝'):
        raise RomError('Toxic Thread requires the verified ROM and pinned move data')
    at = project.move_addition.offset('stats') + MOVE * 12
    if rom.source[0x1d863b9 + MOVE * 12:0x1d863b9 + (MOVE + 1) * 12] != ORIGINAL or rom.read(at, 12) != ORIGINAL:
        raise RomError('Toxic Thread native move record differs')
    with rom.transaction('Apply Champions Toxic Thread speed drop'):
        rom.write(at + 9, b'\xa3')
        if not recognize(rom, MOVE, rom.read(at, 12)):
            raise RomError('Toxic Thread native move readback differs')
    return MOVE
