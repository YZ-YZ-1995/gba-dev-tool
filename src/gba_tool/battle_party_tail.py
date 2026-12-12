"""Reserve one native battle allocation's tail for three reviewed mechanics.

No counters are updated here. Consumers must implement Rage Fist, Last Respects
and Supersweet Syrup separately, using their actual native battle events.
Rules: rh-hideout/pokeemerald-expansion@201cbf9668b92cf66eabff8ba31aeef5314f6a1a.
Champions Rage Fist clears timesGotHit on leaving; the pinned battle_main.c
ClearSetDataOnLeave is authoritative for the later consumer's reset hook.
"""
import hashlib
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

HOOK = 0x1D49200
SOURCE_BEFORE = bytes.fromhex('8c20400000f0d5fa')
BEFORE = bytes.fromhex('8e20400000f0d5fa')
BATTLE_POINTER = 0x02024218
BASE_SIZE, SIZE = 0x11C, 0x130
HITS, FAINTS, SUPERSWEET, PADDING = 0x11C, 0x128, 0x12C, 0x12E
HIT_COUNT, FAINT_COUNT = 12, 4
SUPERSWEET_MASK = 0x0FFF
PINNED_COMMIT = '201cbf9668b92cf66eabff8ba31aeef5314f6a1a'
RULE_SOURCES = {
    'src/battle_main.c': '2d00729bf89dbcd215b611e5793818677c42b4f935fd8737b93e74e88f0c34c6',
    'src/battle_util.c': '7aa77ee929a02edebd76f388213d4d70d9d3aa7a1e65eebe1a2409d7300a4273',
}
# Original native allocation/free, their callers and literal pools, the heap
# allocator and BIOS CpuSet bridge, and the real 02000000/1C000 heap initializer.
DEPENDENCIES = (
    (0x1D491F0, 0x1D493F0, '23109412000c4d0750785d153d73ec7626f0bdaa2e6c5f8cd501cb00f590e6ec'),
    (0x1D49530, 0x1D497B8, '9c20778fb6b32c423ab6d2bad36783e1ba1b97841cadf37fbbcf63b72b5ff30c'),
    (0x988, 0xB88, '5840455f4898fcf87978ad424a3d49aa08ae17fec1d5c7f1809a73d36395869e'),
    (0x1D33500, 0x1D3353C, 'eb997ff33a3c54ae7d46d19c380db8de37573d96b6891761813c5d2d81cc025c'),
    (0x56F28, 0x56F50, '3063f54a115dee867d1183767f3af16157e185f9f94af1a2d391e823b205dfd0'),
    (0x57038, 0x57050, '482598abb6789ffaa9a8e6d07789cdab94070239332dadd0e16f94379fa0e2fb'),
    (0x1D38066, 0x1D3806A, '346d820bfc31cb1bf482e34212ba64188113511418a30c1639f239cf4e9be09e'),
    (0x1D380E0, 0x1D380E4, 'b0ffd1d14ff5813a1a7ddf46e8a0ce84c2a756379c47d306e1a82aa19e5f136a'),
    (0xAF4C, 0xAF56, '8f2417b81b7b4574f3b210e928670b14e4f2936c14eb68db918c0daf8e0c050f'),
    (0xB050, 0xB054, '433ebf5bc03dffa38536673207a21281612cef5faa9bc7a4d5b9be2fdb12cf1a'),
    (0x2E7084, 0x2E7090, '86e6e194b452dd09a30f0d677ded3176dd53c3a62527986e8f9442f1dfefdf6b'),
)


def entry():
    # Rejoin before the original pointer store; the same native free later
    # consumes its actual heap header, with no compiled-in BattleStruct size.
    return _assemble([
        ('h', 0x2098, 0x0040), *_call(0x08000B4C), *_jump(0x09D49208),
        ('label', 'call'), ('h', 0x4718),
    ])


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Battle party tail source fingerprint differs')
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Battle party tail source allocation/lifetime dependency differs')
        current = bytearray(rom.read(start, end-start))
        if start <= HOOK < end:
            current[HOOK-start:HOOK-start+8] = SOURCE_BEFORE
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Battle party tail native heap or lifetime dependency differs')


def approved_extension(rom):
    """Recognize the complete owned 0x130 tail or a verified larger layout.

    Untouched original and reviewed 11C-byte guard-only layouts return False.
    A changed size, hook, runtime, owner, or native dependency raises RomError.
    This helper intentionally does not call the guard owner helper recursively.
    """
    raw = rom.read(HOOK, 8)
    if raw in (SOURCE_BEFORE, BEFORE):
        return False
    target = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    program = entry()
    if (target < 0 or target & 3 or raw != hook(target)
            or (target, target+len(program)) not in rom.allocations):
        raise RomError('Battle party tail hook or complete owned allocation runtime differs')
    if rom.read(target, len(program)) != program:
        from .native_syrup_bomb_storage import approved_storage
        if not approved_storage(rom):
            raise RomError('Battle party tail hook or complete owned allocation runtime differs')
    _dependencies(rom)
    return True


def approved_references(rom):
    if not approved_extension(rom):
        return {}
    return {HOOK+4: struct.unpack('<I', rom.read(HOOK+4, 4))[0]}


def authorize(rom):
    raw = rom.read(HOOK, 8)
    if raw not in (SOURCE_BEFORE, BEFORE):
        approved_extension(rom)
    _dependencies(rom)
    # The existing owner keeps the first two bytes' original authorization.
    from . import native_guard_reactions as guard
    guard.authorize(rom)
    if not rom._writable(HOOK+2, HOOK+8):
        rom.authorize(HOOK+2, HOOK+8, 'Three mechanics native battle allocation tail')


def validate(project):
    try:
        if approved_extension(project.rom):
            from . import native_guard_reactions as guard
            if not guard.approved_references(project.rom):
                raise RomError('Battle party tail requires the complete native guard owner')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Battle party tail: '+str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    from . import native_guard_reactions as guard
    if rom.read(HOOK, 8) != BEFORE or not guard.approved_references(rom):
        raise RomError('Battle party tail requires the installed complete native guard allocation')
    with rom.transaction('Reserve native battle tail for Rage Fist, Last Respects and Supersweet Syrup'):
        payload = entry()
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(HOOK, hook(at))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': at, 'code_bytes': len(payload), 'heap_bytes': SIZE-BASE_SIZE,
            'battle_struct_size': SIZE, 'hits': HITS, 'faints': FAINTS,
            'supersweet': SUPERSWEET, 'padding': PADDING}
