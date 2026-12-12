"""Finish native Booster Energy processing before the first action menu."""
import hashlib
import struct

from . import native_paradox_abilities as paradox
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


HOOK = 0x3B7DC
BEFORE = bytes.fromhex('3949884606273b4e')
DEPENDENCIES = (
    (0x3B628, 0x3B8C4, 'dd3ed981781022df984ff2f7e629ef93f38d1d4fe321e76a4447570f081da7ee'),
    (0x3B8C4, 0x3B904, '3cdac5c4c9ea4226c377606a52df61fe40f09cd8ce934e8dce2e3f3af16e797f'),
    (0x3E018, 0x3E08C, 'ac2f0a4b0e164b3493f15e715c12802770262b77ac18ed459b2ccec434e71923'),
    (0x44458, 0x44498, 'e5ed83dc967723f62c6852dcc0576a1087df1b8fb4cbddf0063c8dc220500e94'),
    (0x3FAF0, 0x3FB4C, '04b04fd62413a73b7d4ebc9a7db2258d2fbdee77b237a2b60befb43d04d35aa4'),
    (0x4B6BC, 0x4B6F4, 'eacf2c10ab3fa12f01d5bb75a0b6f4be5d356850e5992bfd429ec4fac54fb737'),
    (0xA6A54, 0xA6A90, '4570d8e024600d648bc707769f276941f7722e286b212e3719b0ab6230a1925e'),
    (0x1D4AFA8, 0x1D4B018, 'f3fdc8ca3457f7cc2a592a79627014972e594bf96c22a95bfba4a894f708aaaa'),
    (0x1D4B018, 0x1D4B088, '6e14e2161fa15b9c74c42f3f3d15d4df539eabe58b45e5a33088983e2dbb5a0f'),
    (0x1D55108, 0x1D55184, '486b9c63f115aaf82b924ce6b9cefba78347b9aa7e0df71c20b80148afab8d1e'),
    (0x1D77234, 0x1D77238, '157426226d77f102b46a1bc577c94191b7071c9503814adc4fff1f4462d031fc'),
)
# End3 for Symbiosis, followed by an existing held-item animation per position.
SCRIPT = b'\x3F' + b''.join(bytes((0x45, 0x0B + position, 7, 0, 0, 0, 0, 0x3F))
                            for position in range(4))


def _program(sync, script):
    return _assemble([
        # Native sorted entry abilities and held effects have finished. Prime
        # the bytecode stack with the prior cursor before removal can push its
        # Symbiosis subscript. End3 pops both the cursor and the main callback.
        ('ldr', 6, 0x02024218), ('h', 0x6836), ('ldr', 7, paradox.STATE),
        ('h', 0x19F6, 0x8837),
        ('ldr', 0, 0x02024214), ('h', 0x6800), ('ldr', 1, script),
        *_call(0x09D4B019), ('h', 0x2000), *_call(sync),
        ('h', 0x2800), ('b', 0, 'unchanged'),
        ('ldr', 0, 0x02024214), ('h', 0x6800), ('ldr', 1, script),
        ('h', 0x4288), ('b', 1, 'launch'),
        # Only the consuming battler gains a new item-source bit. The
        # animation's native selectors take a position, so no battle globals
        # need to be overwritten for its presentation.
        ('h', 0x8832, 0x407A), ('ldr', 3, 0x8888), ('h', 0x401A),
        ('b', 0, 'launch'), ('h', 0x2100),
        ('label', 'battler'), ('h', 0x2308, 0x421A), ('b', 1, 'position'),
        ('h', 0x0912, 0x3101), ('b', 14, 'battler'),
        ('label', 'position'), ('ldr', 2, 0x02024076),
        ('h', 0x5C52, 0x2303, 0x401A, 0x00D2, 0x1880, 0x3001),
        ('label', 'launch'), *_call(0x08044459),
        *_jump(0x0803B8B3),
        ('label', 'unchanged'), *_call(0x0803FB25),
        # Replay every instruction replaced by the long jump.
        ('ldr', 1, 0x0202449C), ('h', 0x4688, 0x2706),
        ('ldr', 6, 0x0202421C), *_jump(0x0803B7E5),
        ('label', 'call'), ('h', 0x4718),
    ])


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE:
        raise RomError('Paradox opening requires the verified battle entry')
    for start, end, expected in DEPENDENCIES:
        current = bytearray(rom.read(start, end - start))
        if start <= HOOK < end:
            current[HOOK - start:HOOK - start + len(BEFORE)] = BEFORE
        if (hashlib.sha256(rom.source[start:end]).hexdigest() != expected
                or hashlib.sha256(current).hexdigest() != expected):
            raise RomError('Paradox opening native dependency differs at ' + hex(start))


def authorize(rom):
    _dependencies(rom)
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'Native Paradox initial held effect')


def _sync(rom):
    if rom.read(paradox.ENTRY, 8) == paradox.BEFORE[0]:
        raise RomError('Paradox opening requires the complete cached stat runtime')
    return GBA_BASE + paradox._runtime(rom)['sync_all']


def _owned(rom):
    _dependencies(rom)
    entry = rom.pointer(HOOK + 4) - 1
    size = len(_program(0, 0))
    owner = rom.read(entry, size + len(SCRIPT))
    if ((entry, entry + len(owner)) not in rom.allocations
            or rom.read(HOOK, len(BEFORE)) != paradox.hook(entry)
            or owner != _program(_sync(rom), GBA_BASE + entry + size) + SCRIPT):
        raise RomError('Paradox opening complete native owner differs')
    return entry


def validate(project):
    rom = project.rom
    if rom.read(HOOK, len(BEFORE)) == BEFORE:
        return []
    try:
        _owned(rom)
    except (RomError, ValueError, struct.error, OSError) as error:
        return [{'severity': 'error', 'message': 'Paradox opening: ' + str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    sync = _sync(rom)
    if rom.read(HOOK, len(BEFORE)) != BEFORE:
        raise RomError('Paradox opening hook has already changed')
    size = len(_program(0, 0))
    with rom.transaction('Resolve native Booster Energy before the first action menu'):
        entry = _allocate_best(rom, size + len(SCRIPT), 0, len(rom.data))
        script = entry + size
        rom.write(entry, _program(sync, GBA_BASE + script) + SCRIPT)
        rom.write(HOOK, paradox.hook(entry))
        _owned(rom)
    return {'hook': HOOK, 'entry': entry, 'script': script, 'bytes': size + len(SCRIPT),
            'heap_bytes': 0}
