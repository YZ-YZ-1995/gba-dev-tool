"""Reuse the native Protect success roll with Champions' one-third chain."""
import struct
from .dragonize import _allocate_best
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

BLOCK = 0x1d53810
REFERENCE = 0x1d53998
COMMAND = 0x1d772fc
ORIGINAL_TABLE = 0x31c3d8
BEFORE_BLOCK = bytes.fromhex('9b181b7a032b00d99fe05f4a5b009b5a00200193f1f7a2fd019b834200d294e0dae7')
AFTER_BLOCK = (bytes.fromhex('9a18137a062b01d9062313725e4a5b009b5a00200193')
               + _bl(BLOCK+22, 0x1d4536c)
               + bytes.fromhex('019b8342dbd293e0'))
# Native comparison is inclusive; floor(65536 / 3**n) outcomes succeed.
RATES = (65535,) + tuple(65536 // 3**n - 1 for n in range(1, 7))
DATA = struct.pack('<7H', *RATES)
DEPENDENCIES = ((0x1d53794, BLOCK), (0x1d53920, 0x1d53976))


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[BLOCK:BLOCK+len(BEFORE_BLOCK)] != BEFORE_BLOCK
            or struct.unpack_from('<I', rom.source, REFERENCE)[0] != GBA_BASE+ORIGINAL_TABLE
            or rom.source[ORIGINAL_TABLE:ORIGINAL_TABLE+8] != bytes.fromhex('ffffff7fff3fff1f')):
        raise RomError('Champions consecutive protection requires the verified original table')
    for a,b,name in ((BLOCK,BLOCK+len(BEFORE_BLOCK),'Champions Protect chain calculation'),
                     (REFERENCE,REFERENCE+4,'Champions Protect chain table pointer')):
        if not rom._writable(a,b): rom.authorize(a,b,name)


def active(rom):
    pointer = rom.pointer(REFERENCE)
    if (pointer == ORIGINAL_TABLE and rom.read(BLOCK,len(BEFORE_BLOCK)) == BEFORE_BLOCK): return False
    if rom.read(BLOCK,len(AFTER_BLOCK)) != AFTER_BLOCK:
        raise RomError('Protect chain limit and table must be installed together')
    if ((pointer,pointer+len(DATA)) not in rom.allocations or rom.read(pointer,len(DATA)) != DATA):
        raise RomError('Protect chain probability table differs from its registered allocation')
    if (rom.read(COMMAND,4) != struct.pack('<I', 0x09d53795)
            or any(rom.read(a,b-a) != rom.source[a:b] for a,b in DEPENDENCIES)):
        raise RomError('Native Protect chain eligibility, RNG or counter handling differs')
    return True


def validate(project):
    try: active(project.rom)
    except RomError as error: return [{'severity':'error','message':str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if active(rom): raise RomError('Champions Protect chain already installed')
    with rom.transaction('Use Champions consecutive protection chance'):
        table = _allocate_best(rom, len(DATA), 0, len(rom.data))
        rom.write(table, DATA)
        rom.write_pointer(REFERENCE, table)
        rom.write(BLOCK, AFTER_BLOCK)
        active(rom)
    return {'table':table, 'bytes':len(DATA), 'thresholds':RATES}
