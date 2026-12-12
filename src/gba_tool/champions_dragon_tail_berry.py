"""Defer a Dragon Tail target's Sitrus Berry until after forced switching."""

import struct

from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, item_layout
from .native_stat_copy import native_dependency_hooks as stat_copy_hooks
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


GATE, ROUTER, SWITCH = 0x1D69934, 0x1D774AC, 0x444DC
BEFORE_GATE = bytes.fromhex('01212000fef7b4fe')
BEFORE_ROUTER = bytes.fromhex('f55a0508')
BEFORE_SWITCH = bytes.fromhex('004b1847a18fd609')
FORK = 0x1D0611E
PHASE_TAIL = bytes.fromhex(
    'e3006f61d00929047c420202296f61d00983d5001a9f2d081e001500016f61d009'
    '210000040000006f61d0092b04ec2f0202000004006f61d0092eea410202122eeb'
    '410202002e88440202248f6f61d0093d'
)
DRAGON_TAIL, CIRCLE_THROW, SITRUS, PHASE = 525, 509, 142, 30
CURSOR, CURRENT_MOVE, TARGET, MONS = 0x02024214, 0x020241EA, 0x0202420C, 0x02024084
MOVEEND_STATE, ACTIVE, LAST_ITEM = 0x02024488, 0x02024064, 0x02024208
SAME_FAIL, TEXT_FAIL = 0x09D0616F, 0x082D9F1A
HOLD, NATIVE_COMMAND = 0x09D686A5, 0x08055AF5
ITEM_EFFECTS, SWITCH_CALLER = 0x09D68FA1, 0x0804DC93
SWITCH_SCAN_RETURN = 0x2D  # Thumb return address of the mode 3 call in _switch.
DEPENDENCIES = (
    (0x1D0480C, 0x1D04810),       # Shared effect script pointer.
    (0x1D060E7, FORK+len(PHASE_TAIL)),
    (0x1D5973A, 0x1D59760),      # Native move-end phase 30.
    (0x1D6993C, 0x1D6997E),      # Native effective item dispatch.
    (0x1D69A12, 0x1D69A46),      # Native Sitrus Berry threshold, heal and consumption.
    (0x1D686A4, 0x1D686B8),      # Native effective held item getter.
    (0x1D68FA0, 0x1D68FCA),      # The item dispatcher saves LR at sp+52.
    (0x04DC88, 0x04DC98),       # Native switch command's mode 0 item call.
    (0x04DD8E, 0x04DDA0),       # Native early return and shared stack epilogue.
    (0x055AF4, 0x055B48),        # Original E3 alive guard.
    (0x1D771C0, 0x1D771C4),      # Goto.
    (0x1D77224, 0x1D77228),      # Call.
    (0x1D7735C, 0x1D77360),      # Forced switch.
)


def _scripts(at):
    # Original command sequence and failure text. Only the failure branches
    # revisit the native held-item phase before resuming the original script.
    normal = at+len(PHASE_TAIL)
    generic = normal+10
    replay = generic+10
    tail = (PHASE_TAIL.replace(struct.pack('<I', SAME_FAIL), struct.pack('<I', normal))
            .replace(struct.pack('<I', TEXT_FAIL), struct.pack('<I', generic)))
    failure_routes = (struct.pack('<BIBI', 0x41, replay, 0x28, SAME_FAIL)
                      + struct.pack('<BIBI', 0x41, replay, 0x28, TEXT_FAIL))
    retry = struct.pack('<BIBBBBB', 0x2E, MOVEEND_STATE, PHASE, 0x49, 2, PHASE+1, 0x3C)
    return tail+failure_routes+retry, replay+6


def _router(script):
    # Select the Dragon Tail copy while handling this very same E3 command.
    # Other moves, including Circle Throw, use the original script and timing.
    return _assemble([
        ('ldr', 2, CURSOR), ('h', 0x6810), ('ldr', 3, GBA_BASE+FORK),
        ('h', 0x4298), ('b', 1, 'native'),
        ('ldr', 0, CURRENT_MOVE), ('h', 0x8800), ('ldr', 3, DRAGON_TAIL),
        ('h', 0x4298), ('b', 1, 'native'),
        ('ldr', 0, TARGET), ('h', 0x7800, 0x2358, 0x4358), ('ldr', 3, MONS),
        ('h', 0x1818, 0x8DC0, 0x2800 | SITRUS), ('b', 1, 'native'),
        ('ldr', 0, script), ('h', 0x6010),
        ('label', 'native'), ('ldr', 3, NATIVE_COMMAND), ('h', 0x4718),
    ])


def _switch():
    # Only Cmd_switchineffects needs the extra Sitrus check. Pass the original
    # arguments through for all other callers of the ItemBattleEffects thunk.
    return _assemble([
        ('h', 0x4684, 0x4673), ('ldr', 0, SWITCH_CALLER), ('h', 0x4283, 0x4660),
        ('b', 1, 'native'), ('h', 0x2358, 0x434B), ('ldr', 0, MONS),
        ('h', 0x181B, 0x8DDB, 0x2B00 | SITRUS), ('b', 0, 'scan'),
        ('h', 0x2000), ('b', 14, 'native'),
        ('label', 'scan'), ('h', 0xB530), ('ldr', 4, LAST_ITEM), ('h', 0x8825, 0x2003),
        *_call(ITEM_EFFECTS), ('h', 0x2800), ('b', 1, 'handled'), ('h', 0x8025),
        ('label', 'handled'), ('h', 0xBD30),
        ('label', 'native'), ('ldr', 3, ITEM_EFFECTS), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _runtime(retry, switch_return):
    # Console observation: https://www.smogon.com/forums/posts/11142258/
    # Skip only the target's Sitrus on the initial pass. A failed forced
    # switch revisits just that berry through the original engine checks.
    return _assemble([
        ('ldr', 2, CURSOR), ('h', 0x6812), ('ldr', 3, retry),
        ('h', 0x429A), ('b', 0, 'retry'),
        ('ldr', 3, GBA_BASE+FORK-3), ('h', 0x429A), ('b', 1, 'switch'),
        ('ldr', 2, CURRENT_MOVE), ('h', 0x8812), ('ldr', 3, DRAGON_TAIL),
        ('h', 0x429A), ('b', 1, 'native'), ('h', 0x2300), ('b', 14, 'target'),
        ('label', 'retry'), ('h', 0x2301),
        ('label', 'target'), ('ldr', 2, TARGET), ('b', 14, 'holder'),
        ('label', 'switch'), ('h', 0x9B0D), ('ldr', 2, switch_return),
        ('h', 0x4293), ('b', 1, 'native'), ('ldr', 2, ACTIVE), ('h', 0x2301),
        ('label', 'holder'), ('h', 0x7812, 0x42A2),
        ('b', 1, 'other'), ('h', 0x2258, 0x4362), ('ldr', 1, MONS),
        ('h', 0x1852, 0x8DD2, 0x2A00 | SITRUS), ('b', 1, 'other'),
        ('h', 0x2B00), ('b', 0, 'skip'), ('b', 14, 'native'),
        ('label', 'other'), ('h', 0x2B00), ('b', 0, 'native'),
        ('label', 'skip'), ('h', 0x2000), ('b', 14, 'resume'),
        ('label', 'native'), ('h', 0x0020, 0x2101), *_call(HOLD),
        ('label', 'resume'), ('ldr', 3, GBA_BASE+GATE+9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _gate(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE+at+1)


def _stock(rom):
    return (rom.read(GATE, 8), rom.read(ROUTER, 4), rom.read(SWITCH, 8)) == (
        BEFORE_GATE, BEFORE_ROUTER, BEFORE_SWITCH)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[GATE:GATE+8] != BEFORE_GATE
            or rom.source[ROUTER:ROUTER+4] != BEFORE_ROUTER
            or rom.source[SWITCH:SWITCH+8] != BEFORE_SWITCH):
        raise RomError('Dragon Tail Sitrus source fingerprint differs')
    for at, size in ((GATE, 8), (ROUTER, 4), (SWITCH, 8)):
        if not rom._writable(at, at+size):
            rom.authorize(at, at+size, 'Dragon Tail Sitrus Berry order')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.read(FORK, len(PHASE_TAIL)) != PHASE_TAIL:
        raise RomError('Dragon Tail Sitrus native script differs')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Dragon Tail Sitrus native dependency differs at {start:#x}')
    replacements = dict(stat_copy_hooks(rom))
    for at in (0x1D77210, 0x1D77244):  # Cmd_return and Cmd_moveend.
        if replacements.get(at, rom.read(at, 4)) != rom.source[at:at+4]:
            raise RomError(f'Dragon Tail Sitrus shared command differs at {at:#x}')
    table = rom.pointer(0x1CC)
    if any(rom.read(table+12*move, 1) != b'\xB1' for move in (DRAGON_TAIL, CIRCLE_THROW)):
        raise RomError('Dragon Tail or Circle Throw native effect differs')
    items, _ = item_layout(rom)
    if rom.read(items+ITEM_STRIDE*SITRUS+18, 1) != b'\x76':
        raise RomError('Native Sitrus Berry effect differs')


def _owner(rom):
    _dependencies(rom)
    gate_at, router_at = rom.pointer(GATE+4)-1, rom.pointer(ROUTER)-1
    switch_at = rom.pointer(SWITCH+4)-1
    router_size = len(_router(0))
    script_at = rom.pointer(router_at+router_size)
    script, retry = _scripts(GBA_BASE+script_at)
    payloads = ((gate_at, _runtime(retry, GBA_BASE+switch_at+SWITCH_SCAN_RETURN)), (script_at, script),
                (router_at, _router(GBA_BASE+script_at)+struct.pack('<I', GBA_BASE+script_at)),
                (switch_at, _switch()))
    if (rom.read(GATE, 8) != _gate(gate_at) or rom.read(SWITCH, 8) != _gate(switch_at)
            or len({gate_at, router_at, script_at, switch_at}) != len(payloads)):
        raise RomError('Dragon Tail Sitrus hook or runtime pointers differ')
    for at, data in payloads:
        if at%4 or (at, at+len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Dragon Tail Sitrus owned runtime differs')
    return gate_at, router_at, script_at, switch_at


def approved_references(rom):
    try:
        if not _stock(rom):
            gate, router, _, switch = _owner(rom)
            return {GATE+4: GBA_BASE+gate+1, ROUTER: GBA_BASE+router+1,
                    SWITCH+4: GBA_BASE+switch+1}
    except (RomError, ValueError, struct.error):
        pass
    return {}


def validate(project):
    try:
        if not _stock(project.rom):
            _owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if not _stock(rom):
        raise RomError('Dragon Tail Sitrus hook has already changed')
    _dependencies(rom)
    switch = _switch()
    script_size, gate_size, router_size = len(_scripts(0)[0]), len(_runtime(0, 0)), len(_router(0))+4
    with rom.transaction('Order Dragon Tail before the target Sitrus Berry'):
        script_at = _allocate_best(rom, script_size, 0, len(rom.data))
        gate_at = _allocate_best(rom, gate_size, 0, len(rom.data))
        router_at = _allocate_best(rom, router_size, 0, len(rom.data))
        switch_at = _allocate_best(rom, len(switch), 0, len(rom.data))
        script, retry = _scripts(GBA_BASE+script_at)
        script_ptr = struct.pack('<I', GBA_BASE+script_at)
        rom.write(script_at, script)
        rom.write(gate_at, _runtime(retry, GBA_BASE+switch_at+SWITCH_SCAN_RETURN))
        rom.write(router_at, _router(GBA_BASE+script_at)+script_ptr)
        rom.write(switch_at, switch)
        rom.write(SWITCH, _gate(switch_at))
        rom.write(GATE, _gate(gate_at))
        rom.write(ROUTER, struct.pack('<I', GBA_BASE+router_at+1))
        _owner(rom)
    return {'move': DRAGON_TAIL, 'item': SITRUS, 'runtime': [gate_at, router_at, script_at, switch_at],
            'runtime_bytes': script_size+gate_size+router_size+len(switch)}
