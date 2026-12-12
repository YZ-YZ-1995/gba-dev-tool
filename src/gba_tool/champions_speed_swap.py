"""Keep an active Speed Swap through native and projected Mega Evolution."""

import hashlib
from pathlib import Path
import struct

from . import battle_party_tail as tail, native_supersweet_syrup as syrup
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


SWAP, COMMIT, SWITCH = 0x1D7A0F4, 0x1D5B904, 0x4C9D0
BEFORE = {
    SWAP: struct.pack('<I', 0x09D61C29),
    COMMIT: bytes.fromhex('f7b50400e9f7c8ff'),
    SWITCH: bytes.fromhex('002904d0281c7843'),
}
# The lower twelve bits are Supersweet Syrup's twelve party flags. Its native
# helper updates the original halfword with OR, retaining the upper nibble.
FLAGS = tail.SUPERSWEET + 1
FLAG = 0x10
MONS, ATTACKER = 0x02024084, 0x0202420B
COMMIT_GATE = 0x09D4589D
DEPENDENCIES = (
    (0x1D06228, 0x1D0623A),  # Speed Swap's various A9 invocation.
    (0x1D61C28, 0x1D61C50),  # Native raw Speed swap and operand locations.
    (0x1D68670, 0x1D6869A),  # Various dispatch and table literal.
    (0x1D5B90C, 0x1D5B914),  # Mega entry gate continuation.
    (0x4C9BC, SWITCH), (SWITCH + 8, 0x4C9DE),
)


def swap_code():
    # Mark both active slots before the native effect exchanges their Speed.
    return _assemble([
        ('ldr', 2, tail.BATTLE_POINTER), ('h', 0x6812, 0x2A00), ('b', 0, 'native'),
        ('ldr', 3, FLAGS), ('h', 0x18D2), ('ldr', 3, ATTACKER),
        ('h', 0x7818, 0x7859, 0x2300 | FLAG, 0x4083, 0x2000 | FLAG, 0x4088,
         0x4318, 0x7811, 0x4308, 0x7010),
        ('label', 'native'), ('ldr', 3, 0x09D61C29), ('h', 0x4718),
    ])


def native_commit():
    # The original decoder already saved its caller's LR before this resume.
    return _assemble([
        ('h', 0xB5F7, 0x0004), *_call(COMMIT_GATE),
        ('ldr', 3, GBA_BASE + COMMIT + 9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def commit_code(resume):
    # Here Speed Swap edits only BattlePokemon. The normal PartyMon stat
    # update is needed to load the natural Mega Speed on the next switch-in.
    return _assemble([
        ('h', 0xB570, 0x0004, 0x2500, 0x2C03), ('b', 8, 'commit'),
        ('ldr', 6, tail.BATTLE_POINTER), ('h', 0x6836, 0x2E00), ('b', 0, 'commit'),
        ('ldr', 3, FLAGS), ('h', 0x5CF6, 0x40E6, 0x06F6), ('b', 5, 'commit'),
        ('ldr', 6, MONS), ('h', 0x2558, 0x4365, 0x19AD, 0x88EE),
        ('label', 'commit'), ('h', 0x0020), *_call(resume),
        ('h', 0x2800), ('b', 0, 'done'), ('h', 0x2D00), ('b', 0, 'done'),
        ('h', 0x80EE), ('label', 'done'), ('h', 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def switch_code():
    # Both the ordinary switch and Baton Pass load the new occupant first.
    # R5 contains the native battler index. Keep the other three bits intact.
    return _assemble([
        ('h', 0xB403), ('ldr', 0, tail.BATTLE_POINTER), ('h', 0x6800, 0x2800),
        ('b', 0, 'original'), ('ldr', 1, FLAGS), ('h', 0x1840, 0x7801,
            0x2300 | FLAG, 0x40AB, 0x4399, 0x7001),
        ('label', 'original'), ('h', 0xBC03, 0x2900), ('b', 0, 'no_item'),
        ('h', 0x1C28, 0x4378), ('ldr', 3, 0x0804C9D9), ('h', 0x4718),
        ('label', 'no_item'), ('ldr', 3, 0x0804C9DF), ('h', 0x4718),
    ])


def _programs():
    commit_size = len(commit_code(0))
    return {
        SWAP: lambda at: swap_code(),
        COMMIT: lambda at: commit_code(GBA_BASE + at + commit_size) + native_commit(),
        SWITCH: lambda at: switch_code(),
    }


def _hook(site, address):
    pointer = struct.pack('<I', GBA_BASE + address + 1)
    return pointer if site == SWAP else bytes.fromhex('004b1847') + pointer


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[a:a + len(b)] != b for a, b in BEFORE.items())
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES)):
        raise RomError('Champions Speed Swap native event paths differ')
    if not tail.approved_extension(rom):
        raise RomError('Champions Speed Swap requires the existing battle tail')
    syrup._owned(rom)


def _owner(rom):
    _dependencies(rom)
    addresses = {}
    for site, code_at in _programs().items():
        address = rom.pointer(site if site == SWAP else site + 4) - 1
        program = code_at(address)
        if (address & 3 or (address, address + len(program)) not in rom.allocations
                or rom.read(site, len(BEFORE[site])) != _hook(site, address)
                or rom.read(address, len(program)) != program):
            raise RomError('Champions Speed Swap native hook or allocation differs')
        addresses[site] = address
    if len(set(addresses.values())) != len(BEFORE):
        raise RomError('Champions Speed Swap native event allocations overlap')
    return addresses


def effective_commit(rom):
    raw = rom.read(COMMIT, len(BEFORE[COMMIT]))
    if raw != BEFORE[COMMIT]:
        _owner(rom)
    return BEFORE[COMMIT]


def approved_references(rom):
    try:
        return {site if site == SWAP else site + 4: GBA_BASE + address + 1
                for site, address in _owner(rom).items()}
    except (RomError, ValueError, struct.error):
        return {}


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a + len(b)] != b for a, b in BEFORE.items()):
        raise RomError('Champions Speed Swap requires the verified native source')
    for site, before in BEFORE.items():
        if not rom._writable(site, site + len(before)):
            rom.authorize(site, site + len(before), 'Champions Speed Swap battle state')


def validate(project):
    rom = project.rom
    if all(rom.read(site, len(before)) == before for site, before in BEFORE.items()):
        return []
    try:
        _owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    rules = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/battle_util.c'
    source = rules.read_bytes()
    if (hashlib.sha256(source).hexdigest() != tail.RULE_SOURCES['src/battle_util.c']
            or source.count(b'speedSwapped && GetConfig(B_MEGA_EVO_SPEED_SWAP) >= GEN_CHAMPIONS') != 2
            or any(rom.read(site, len(before)) != before for site, before in BEFORE.items())):
        raise RomError('Champions Speed Swap requires its pinned rule and original native hooks')

    total = 0
    with rom.transaction('Retain Speed Swap across Champions Mega Evolution'):
        for site, code_at in _programs().items():
            size = len(code_at(0))
            address = _allocate_best(rom, size, 0, len(rom.data))
            rom.write(address, code_at(address))
            rom.write(site, _hook(site, address))
            total += size
        addresses = _owner(rom)
    return {'runtime': addresses, 'bytes': total, 'extra_heap_bytes': 0,
            'flag_byte': FLAGS, 'flag_mask': FLAG * 15}
